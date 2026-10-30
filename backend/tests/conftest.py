import os

os.environ["LLM_BASE_URL"] = "http://fake-gateway.invalid/v1"   # tests must never reach a real gateway
os.environ["LLM_API_KEY"] = "sk-test-not-real"                  # dummy value, not a secret

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.services.llm import ChatResult, Usage, get_llm  # noqa: E402


class FakeLLM:
    """Stands in for LLMService. Set .reply or .error before sending a request."""

    def __init__(self) -> None:
        self.reply = "Hello from the fake model."
        self.error: Exception | None = None
        self.calls: list[list[dict[str, str]]] = []
        self.temperatures: list[float] = []

    def chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> ChatResult:
        self.calls.append(list(messages))
        self.temperatures.append(temperature)
        if self.error is not None:
            raise self.error
        return ChatResult(
            reply=self.reply,
            usage=Usage(prompt_tokens=12, completion_tokens=8, total_tokens=20),
            model="course-chat",
            latency_ms=5,
        )


@pytest.fixture
def fake_llm() -> Iterator[FakeLLM]:
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(fake_llm: FakeLLM) -> TestClient:
    return TestClient(app)
