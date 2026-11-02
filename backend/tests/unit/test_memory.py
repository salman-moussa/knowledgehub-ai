"""memory.window() and memory.rewrite_query() (Lab 07, steps 2 and 3). No database, no network: FakeLLM only."""

import logging

import pytest

from app.services import memory
from app.services.llm import LLMTimeoutError
from app.services.memory import estimate_tokens, rewrite_query, window

pytestmark = pytest.mark.lab07

TL55 = "What is the warranty on the TL-55 torque wrench?"
TL55_ANSWER = "The TL-55 torque wrench has a 24-month warranty [1]."
FOLLOW_UP = "And for the HX-200?"
REWRITE = "What is the warranty on the HX-200 respirator?"


def msg(role: str, content: str) -> dict[str, str]:
    return {"role": role, "content": content}


def turns(n: int) -> list[dict[str, str]]:
    """n messages, user and assistant in turn, each 36 characters long (13 estimated tokens)."""
    return [msg("user" if i % 2 == 0 else "assistant", f"message {i:02d} ".ljust(36, ".")) for i in range(n)]


# ---------------------------------------------------------------- window()

def test_window_keeps_newest_messages_in_order() -> None:
    history = turns(8)

    kept = window(history, max_tokens=1500, max_messages=4)

    assert kept == history[-4:]  # the newest four, oldest first


def test_window_respects_token_budget() -> None:
    history = turns(8)
    assert estimate_tokens(history[0]["content"]) == 13

    kept = window(history, max_tokens=13 * 4 + 5)  # room for four messages, not five

    assert kept == history[-4:]
    assert sum(estimate_tokens(m["content"]) for m in kept) <= 13 * 4 + 5


def test_window_never_starts_with_assistant() -> None:
    history = turns(8)

    kept = window(history, max_tokens=1500, max_messages=3)  # the newest three start with an assistant answer

    assert [m["role"] for m in kept] == ["user", "assistant"]
    assert kept == history[-2:]


def test_window_skips_tool_messages() -> None:
    history = [msg("user", "Stock of HX-200 in Rotterdam?"), msg("tool", '{"on_hand": 140}'),
               msg("assistant", "There are 140 units [tool]."), msg("user", "And in Casablanca?")]

    kept = window(history)

    assert [m["role"] for m in kept] == ["user", "assistant", "user"]
    assert all(m["role"] != "tool" for m in kept)


def test_window_empty_when_single_message_exceeds_budget() -> None:
    pasted_log = "x" * 20_000
    history = [msg("user", "Short question?"), msg("assistant", "Short answer."), msg("user", pasted_log)]

    # Stop at the first message that does not fit: never skip it and keep older ones.
    assert window(history, max_tokens=100) == []


# ---------------------------------------------------------------- rewrite_query()

def test_rewrite_skips_model_on_first_turn(fake_llm) -> None:
    assert rewrite_query(TL55, []) == TL55
    assert fake_llm.calls == []


def test_rewrite_uses_history(fake_llm) -> None:
    fake_llm.reply = REWRITE

    result = rewrite_query(FOLLOW_UP, [msg("user", TL55), msg("assistant", TL55_ANSWER)])

    assert result == REWRITE
    assert len(fake_llm.calls) == 1
    assert fake_llm.temperatures == [0.0]
    prompt = fake_llm.calls[0][-1]["content"]
    assert f"User: {TL55}" in prompt and f"Assistant: {TL55_ANSWER}" in prompt
    assert FOLLOW_UP in prompt
    assert "{history}" not in prompt and "{question}" not in prompt


def test_rewrite_survives_braces_in_history(fake_llm) -> None:
    fake_llm.reply = "What does the {sku} placeholder mean in the HX-200 order form?"
    history = [msg("user", "What does {sku} mean?"), msg("assistant", "It is the product code {0} [1].")]

    result = rewrite_query("And in the HX-200 order form?", history)

    assert result == fake_llm.reply
    assert "What does {sku} mean?" in fake_llm.calls[0][-1]["content"]


def test_rewrite_falls_back_on_llm_error(fake_llm, caplog: pytest.LogCaptureFixture) -> None:
    fake_llm.error = LLMTimeoutError()

    with caplog.at_level(logging.WARNING, logger=memory.__name__):
        result = rewrite_query(FOLLOW_UP, [msg("user", TL55), msg("assistant", TL55_ANSWER)])

    assert result == FOLLOW_UP
    assert len(fake_llm.calls) == 1
    assert "rewrite_failed" in caplog.messages
    assert TL55 not in caplog.text  # never log message content


def test_rewrite_falls_back_on_empty_or_long_output(fake_llm, caplog: pytest.LogCaptureFixture) -> None:
    history = [msg("user", TL55), msg("assistant", TL55_ANSWER)]

    for reply in ["", "   \n  ", "x" * 401]:
        fake_llm.reply = reply
        caplog.clear()
        with caplog.at_level(logging.WARNING, logger=memory.__name__):
            assert rewrite_query(FOLLOW_UP, history) == FOLLOW_UP
        assert "rewrite_rejected" in caplog.messages

    assert len(fake_llm.calls) == 3
