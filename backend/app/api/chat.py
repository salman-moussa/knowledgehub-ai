import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException

from app.schemas import ChatRequest, ChatResponse, UsageOut
from app.services.llm import (
    LLMAuthError,
    LLMError,
    LLMRateLimitError,
    LLMService,
    LLMTimeoutError,
    get_llm,
)

logger = logging.getLogger(__name__)
router = APIRouter(tags=["chat"])

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"
DEFAULT_TEMPERATURE = 0.2

ERROR_STATUS: dict[type[LLMError], int] = {
    # TODO(lab-01): LLMTimeoutError -> 504, LLMAuthError -> 502, LLMRateLimitError -> 429
}


def load_system_prompt() -> str:
    return (PROMPTS_DIR / "system_prompt.md").read_text(encoding="utf-8")


def build_messages(req: ChatRequest) -> list[dict[str, str]]:
    # TODO(lab-01): system message first, then every request message as {"role": ..., "content": ...}
    ...


@router.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest, llm: LLMService = Depends(get_llm)) -> ChatResponse:
    temperature = req.temperature if req.temperature is not None else DEFAULT_TEMPERATURE
    try:
        result = llm.chat(build_messages(req), temperature=temperature)
    except LLMError as exc:
        # TODO(lab-01): log a warning with the error code only (never the message content)
        # TODO(lab-01): raise HTTPException with status from ERROR_STATUS (default 502)
        #               and detail={"code": exc.code, "message": exc.safe_message}
        ...
    # TODO(lab-01): return ChatResponse with the reply and usage
    ...
