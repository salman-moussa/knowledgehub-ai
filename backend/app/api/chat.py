import logging
from collections.abc import Iterator
from dataclasses import asdict
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.schemas import ChatRequest, ChatResponse, UsageOut
from app.services.llm import (
    LLMAuthError,
    LLMError,
    LLMRateLimitError,
    LLMService,
    LLMTimeoutError,
    Usage,
    get_llm,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
DEFAULT_TEMPERATURE = 0.2

ERROR_STATUS: dict[type[LLMError], int] = {
    LLMTimeoutError: 504,
    LLMAuthError: 502,
    LLMRateLimitError: 429,
}


def load_system_prompt() -> str:
    return (PROMPTS_DIR / "system_prompt.md").read_text(encoding="utf-8")


def build_messages(req: ChatRequest) -> list[dict[str, str]]:
    system = {"role": "system", "content": load_system_prompt()}
    return [system, *({"role": m.role, "content": m.content} for m in req.messages)]


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, llm: LLMService = Depends(get_llm)) -> ChatResponse:
    temperature = req.temperature if req.temperature is not None else DEFAULT_TEMPERATURE
    try:
        result = llm.chat(build_messages(req), temperature=temperature)
    except LLMError as exc:
        logger.warning("llm_call_failed", extra={"error_code": exc.code})
        status = ERROR_STATUS.get(type(exc), 502)
        raise HTTPException(status_code=status, detail={"code": exc.code, "message": exc.safe_message}) from exc
    usage = result.usage
    return ChatResponse(
        reply=result.reply,
        usage=UsageOut(
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            total_tokens=usage.total_tokens,
        ),
    )


@router.post("/chat/stream", response_class=EventSourceResponse)
def chat_stream(req: ChatRequest, llm: LLMService = Depends(get_llm)) -> Iterator[ServerSentEvent]:
    temperature = req.temperature if req.temperature is not None else DEFAULT_TEMPERATURE
    messages = build_messages(req)
    usage: Usage | None = None
    finish_reason: str | None = None
    try:
        for chunk in llm.stream_chat(messages, temperature=temperature):
            if chunk.text:
                yield ServerSentEvent(event="token", data={"text": chunk.text})
            if chunk.usage is not None:
                usage = chunk.usage
            if chunk.finish_reason is not None:
                finish_reason = chunk.finish_reason
    except LLMError as exc:
        logger.warning("llm_stream_failed", extra={"error_code": exc.code})
        yield ServerSentEvent(event="error", data={"code": exc.code, "message": exc.safe_message})
        return
    yield ServerSentEvent(
        event="done",
        data={"usage": asdict(usage) if usage else None, "finish_reason": finish_reason},
    )
