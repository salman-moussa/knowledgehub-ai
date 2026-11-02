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
    # TODO(lab-07): walk reversed(history); skip non user/assistant roles;
    #               stop when len(kept) >= limit or used + cost > budget
    # TODO(lab-07): reverse kept, then drop leading assistant messages
    return kept


def _format_history(history: list[ChatMessage]) -> str:
    lines = []
    for message in history[-REWRITE_HISTORY_MESSAGES:]:
        speaker = "User" if message["role"] == "user" else "Assistant"
        lines.append(f"{speaker}: {message['content'][:REWRITE_SNIPPET_CHARS]}")
    return "\n".join(lines)


def rewrite_query(question: str, history: list[ChatMessage]) -> str:
    """Turn a follow-up into a standalone search query. Falls back to the question."""
    # TODO(lab-07): if there is no history, return the question without calling the model

    prompt = REWRITE_PROMPT.replace("{history}", _format_history(history)).replace(
        "{question}", question
    )
    # TODO(lab-07): call llm.chat([{"role": "user", "content": prompt}],
    #               temperature=0.0, max_tokens=80) inside try/except llm.LLMError;
    #               on error: logger.warning("rewrite_failed", ...) and return question
    # TODO(lab-07): take the first non-empty line, strip spaces and double quotes;
    #               if empty or longer than MAX_REWRITE_CHARS (400): log and return question
    return question
