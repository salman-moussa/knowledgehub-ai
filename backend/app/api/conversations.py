"""Persistent multi-turn conversations (Session 7, Prompt F1).

Every route with {conversation_id} depends on owned_conversation(): the single owner check. A conversation of
another user and a missing one give the same 404, so the response never confirms that an id exists.
Message content is never logged: only ids, lengths, counts and error codes.
Session 8: the answer may use live data tools (by the user's role); each executed call is sent as a `tool_call`
event before the answer and stored in messages.tool_calls of the assistant message.
"""

import logging
from collections.abc import Iterator
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Conversation, KnowledgeBase, Message, User
from app.schemas import ConversationCreate, ConversationOut, MessageIn, MessageOut
from app.services import llm, memory, rag
from app.services.embeddings import EmbeddingError
from app.services.security import rbac
from app.services.security.auth import get_current_user
from app.services.security.ratelimit import chat_rate_limit

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/conversations", tags=["conversations"])

TITLE_CHARS = 60
NOT_FOUND = {"code": "conversation_not_found", "message": "Conversation not found"}


def make_title(text: str, limit: int = TITLE_CHARS) -> str:
    """The first question, cut to `limit` characters at a word boundary."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[: limit + 1].rsplit(" ", 1)[0]
    return cut if cut and len(cut) <= limit else text[:limit]


def owned_conversation(
    conversation_id: UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Conversation:
    """The single owner check. Every /conversations/{id} route depends on it."""
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user.id,
        )
    )
    if conversation is None:
        # 404, not 403: do not confirm that someone else's conversation exists
        raise HTTPException(status_code=404, detail=NOT_FOUND)
    return conversation


def readable_conversation(
    conversation: Conversation = Depends(owned_conversation),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Conversation:
    """The owner check plus the knowledge base check, for every new message. It is a dependency because the
    body of the streaming route runs after the 200 has been sent: a 403 raised there could not reach the client."""
    # The STORED kb_id, never one from the request: rights removed yesterday stop an old conversation today.
    rbac.require_kb_access(conversation.kb_id, rbac.allowed_kb_ids(user, db))
    return conversation


@router.get("", response_model=list[ConversationOut])
def list_conversations(
    db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> list[Conversation]:
    """The caller's own conversations, most recently used first."""
    return list(db.scalars(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .order_by(Conversation.updated_at.desc(), Conversation.created_at.desc())
    ))


@router.post("", response_model=ConversationOut, status_code=201)
def create_conversation(
    body: ConversationCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
) -> Conversation:
    if db.get(KnowledgeBase, body.kb_id) is None:
        raise HTTPException(404, detail={"code": "kb_not_found", "message": "knowledge base not found"})
    rbac.require_kb_access(body.kb_id, rbac.allowed_kb_ids(user, db))
    conversation = Conversation(user_id=user.id, kb_id=body.kb_id, title=body.title)
    db.add(conversation)
    db.commit()
    db.refresh(conversation)
    logger.info("conversation_created", extra={"conversation_id": str(conversation.id)})
    return conversation


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
def list_messages(
    conversation: Conversation = Depends(owned_conversation),
    db: Session = Depends(get_db),
) -> list[Message]:
    return list(db.scalars(
        select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id)
    ))


@router.post("/{conversation_id}/messages", response_class=EventSourceResponse)
def post_message(
    body: MessageIn,
    conversation: Conversation = Depends(readable_conversation),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    _: None = Depends(chat_rate_limit),  # the same bucket as /api/chat/stream
) -> Iterator[ServerSentEvent]:
    """Owner check (dependency), history from the database, window, rewrite, store the user message, stream the
    answer, store the assistant message. Ends with exactly one done event or one error event."""
    rows = db.scalars(
        select(Message)
        .where(Message.conversation_id == conversation.id, Message.role.in_(("user", "assistant")))
        .order_by(Message.id)
    ).all()
    recent = memory.window([{"role": m.role, "content": m.content} for m in rows])
    rewritten = memory.rewrite_query(body.content, recent)
    user_message = Message(
        conversation_id=conversation.id, role="user", content=body.content,
        rewritten_query=rewritten if rewritten != body.content else None,
    )
    db.add(user_message)
    if conversation.title is None:
        conversation.title = make_title(body.content)
    db.commit()
    logger.info("conversation_turn", extra={
        "conversation_id": str(conversation.id), "history_messages": len(recent),
        "question_chars": len(body.content), "rewritten": user_message.rewritten_query is not None,
    })

    parts: list[str] = []
    answer: str | None = None
    citations: list[dict[str, Any]] = []
    tool_calls: list[dict[str, Any]] = []
    usage: dict[str, Any] = {}
    try:
        for kind, payload in rag.stream_answer(
            body.content, conversation.kb_id, allowed_kb_ids=rbac.allowed_kb_ids(user, db), history=recent,
            retrieval_query=rewritten, user=user,
        ):
            if kind == "tool_call":
                tool_calls.append(payload)
                yield ServerSentEvent(event="tool_call", data=payload)
            elif kind == "token":
                parts.append(payload)
                yield ServerSentEvent(event="token", data={"text": payload})
            elif kind == "answer":
                answer = payload
            elif kind == "citations":
                citations = payload
                yield ServerSentEvent(event="citations", data={"citations": payload})
            elif kind == "usage":
                usage = payload
    except llm.LLMError as exc:
        logger.exception("conversation_answer_failed", extra={"conversation_id": str(conversation.id)})
        yield ServerSentEvent(event="error", data={"code": exc.code, "message": exc.safe_message})
        return
    except EmbeddingError:
        logger.exception("conversation_answer_failed", extra={"conversation_id": str(conversation.id)})
        yield ServerSentEvent(
            event="error", data={"code": "embedding_unavailable", "message": "embedding service unavailable, try again"}
        )
        return

    content = answer if answer is not None else "".join(parts)  # the validated text, as in /api/chat/stream
    assistant_message = Message(
        conversation_id=conversation.id, role="assistant", content=content,
        citations=citations, tool_calls=tool_calls or None, model=get_settings().chat_model, **usage,
    )
    db.add(assistant_message)
    conversation.updated_at = func.now()
    db.commit()
    yield ServerSentEvent(
        event="done",
        data={"usage": usage, "finish_reason": "stop", "message_id": assistant_message.id,
              "rewritten_query": user_message.rewritten_query, "answer": content},
    )
