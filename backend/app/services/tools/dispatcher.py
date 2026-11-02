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
        # TODO(lab-08): no tool calls -> yield {"type": "final", "text": ..., "iterations": iteration}; return
        # TODO(lab-08): last iteration and still tool calls -> break (execute nothing)
        # TODO(lab-08): append ONE assistant message with "tool_calls":
        #   [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": c.arguments}}]
        # TODO(lab-08): for each call: outcome = registry.execute(call.name, call.arguments, user)
        #   append {"role": "tool", "tool_call_id": call.id, "content": json.dumps(outcome, default=str)}
        #   (if the JSON is longer than MAX_RESULT_CHARS, send {"ok": false, "error": "result_too_large"})
        #   yield {"type": "tool_call", "id", "name", "arguments", "ok", "error", "iteration"}
    # TODO(lab-08): logger.warning("tool_loop_limit", ...) and yield the final LIMIT_MESSAGE event
    raise NotImplementedError("TODO(lab-08): dispatcher.run()")
