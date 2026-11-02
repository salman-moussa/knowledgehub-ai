"""The tool loop (Session 8): the model asks for tools, the backend runs them, the model answers.

One iteration is one model call; several tool calls in one response count as one iteration. After
MAX_TOOL_ITERATIONS model calls the loop stops: if the last response still asks for tools, nothing is executed and
the user gets LIMIT_MESSAGE. run() is a generator, so the UI can show each tool call while the next model call runs.
"""

import json
import logging
from collections.abc import Callable, Iterator
from typing import Any

from app.models import User
from app.services import llm
from app.services.tools import registry

logger = logging.getLogger(__name__)

MAX_TOOL_ITERATIONS = 3  # model calls per user turn
MAX_RESULT_CHARS = 4000
LIMIT_MESSAGE = (
    "I could not finish this request within the tool-call limit. "
    "Please ask a narrower question."
)


def _tool_message(call: llm.ToolCall, outcome: dict[str, Any]) -> dict[str, str]:
    content = json.dumps(outcome, default=str)
    if len(content) > MAX_RESULT_CHARS:
        content = json.dumps({"ok": False, "error": "result_too_large"})
    return {"role": "tool", "tool_call_id": call.id, "content": content}


def run(
    messages: list[dict[str, Any]],
    user: User,
    chat: Callable[..., llm.LLMResult] | None = None,
) -> Iterator[dict[str, Any]]:
    """Yield {"type": "tool_call", ...} events while working, then exactly one {"type": "final", ...} event."""
    chat = chat or llm.chat
    convo = list(messages)  # never mutate the caller's list
    tools = registry.schemas_for(user.role)
    for iteration in range(1, MAX_TOOL_ITERATIONS + 1):
        result = chat(convo, tools=tools)
        if not result.tool_calls:
            yield {"type": "final", "text": result.text or "", "iterations": iteration}
            return
        if iteration == MAX_TOOL_ITERATIONS:
            break  # the model still wants tools: stop here, do not execute

        convo.append(
            {
                "role": "assistant",
                "content": result.text,
                "tool_calls": [
                    {"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}
                    for c in result.tool_calls
                ],
            }
        )
        for call in result.tool_calls:
            outcome = registry.execute(call.name, call.arguments, user)
            convo.append(_tool_message(call, outcome))
            yield {
                "type": "tool_call",
                "id": call.id,
                "name": call.name,
                "arguments": call.arguments,
                "ok": outcome["ok"],
                "error": outcome.get("error"),
                "iteration": iteration,
            }

    logger.warning("tool_loop_limit", extra={"user_id": str(user.id), "iterations": MAX_TOOL_ITERATIONS})
    yield {"type": "final", "text": LIMIT_MESSAGE, "iterations": MAX_TOOL_ITERATIONS}
