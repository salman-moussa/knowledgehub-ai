"""Conversation memory: the history window and standalone query rewriting."""

from __future__ import annotations

import logging
import math
from pathlib import Path

from app.config import settings
from app.services import llm

logger = logging.getLogger(__name__)

ChatMessage = dict[str, str]

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "rewrite_prompt.md"
REWRITE_PROMPT = PROMPT_PATH.read_text(encoding="utf-8")

PER_MESSAGE_OVERHEAD = 4  # role markers and separators the API adds per message
REWRITE_HISTORY_MESSAGES = 6  # the rewriter needs less context than the answer
REWRITE_SNIPPET_CHARS = 500  # long assistant answers are cut for the rewriter
MAX_REWRITE_CHARS = 400


def estimate_tokens(text: str) -> int:
    """Provider-neutral estimate: about 4 characters per token, plus message overhead."""
    return math.ceil(len(text) / 4) + PER_MESSAGE_OVERHEAD


def window(
    history: list[ChatMessage],
    max_tokens: int | None = None,
    max_messages: int | None = None,
) -> list[ChatMessage]:
    """Return the most recent user/assistant messages that fit the budget, oldest first."""
    budget = settings.history_token_budget if max_tokens is None else max_tokens
    limit = settings.history_max_messages if max_messages is None else max_messages

    kept: list[ChatMessage] = []
    used = 0
    for message in reversed(history):
        if message["role"] not in ("user", "assistant"):
            continue  # tool results are live data: fetch again, never replay
        cost = estimate_tokens(message["content"])
        if len(kept) >= limit or used + cost > budget:
            break
        kept.append(message)
        used += cost

    kept.reverse()
    while kept and kept[0]["role"] != "user":
        kept.pop(0)  # never start the window with an orphaned assistant reply
    return kept


def _format_history(history: list[ChatMessage]) -> str:
    lines = []
    for message in history[-REWRITE_HISTORY_MESSAGES:]:
        speaker = "User" if message["role"] == "user" else "Assistant"
        lines.append(f"{speaker}: {message['content'][:REWRITE_SNIPPET_CHARS]}")
    return "\n".join(lines)


def rewrite_query(question: str, history: list[ChatMessage]) -> str:
    """Turn a follow-up into a standalone search query. Falls back to the question."""
    if not history:
        return question  # first turn: nothing to resolve, no model call

    prompt = REWRITE_PROMPT.replace("{history}", _format_history(history)).replace(
        "{question}", question
    )
    try:
        result = llm.chat([{"role": "user", "content": prompt}], temperature=0.0, max_tokens=80)
    except llm.LLMError as exc:
        logger.warning("rewrite_failed", extra={"error": type(exc).__name__})
        return question

    text = (result.reply or "").strip()
    rewritten = text.splitlines()[0].strip().strip('"') if text else ""
    if not rewritten or len(rewritten) > MAX_REWRITE_CHARS:
        logger.warning("rewrite_rejected", extra={"length": len(rewritten)})
        return question
    return rewritten
