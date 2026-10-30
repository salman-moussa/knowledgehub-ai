"""embed_texts and cosine_similarity with a fake client: no network, no real waiting."""

import math
from types import SimpleNamespace

import httpx
import openai
import pytest

from app.services.embeddings import EmbeddingError, cosine_similarity, embed_texts

DIM = 768
REQUEST = httpx.Request("POST", "http://fake-gateway.invalid/v1/embeddings")


def fake_vector(text: str, dim: int = DIM) -> list[float]:
    """A different vector for every text length, so tests can check which text a vector belongs to."""
    return [float(len(text))] + [0.0] * (dim - 1)


def rate_limit_error(retry_after: str | None = None) -> openai.RateLimitError:
    headers = {"retry-after": retry_after} if retry_after is not None else {}
    response = httpx.Response(429, headers=headers, request=REQUEST)
    return openai.RateLimitError("rate limited", response=response, body=None)


def auth_error() -> openai.AuthenticationError:
    response = httpx.Response(401, request=REQUEST)
    return openai.AuthenticationError("invalid key", response=response, body=None)


class FakeEmbeddings:
    def __init__(self, failures: list[Exception], dim: int, reverse: bool) -> None:
        self.failures = list(failures)
        self.dim = dim
        self.reverse = reverse
        self.calls: list[list[str]] = []

    def create(self, *, model: str, input: list[str], dimensions: int) -> SimpleNamespace:
        self.calls.append(list(input))
        if self.failures:
            raise self.failures.pop(0)
        data = [SimpleNamespace(index=i, embedding=fake_vector(t, self.dim)) for i, t in enumerate(input)]
        if self.reverse:  # the API does not promise the order of data
            data.reverse()
        return SimpleNamespace(data=data)


class FakeClient:
    """Stands in for openai.OpenAI. failures are raised by the first calls, one per call."""

    def __init__(self, failures: list[Exception] | None = None, dim: int = DIM, reverse: bool = False) -> None:
        self.embeddings = FakeEmbeddings(failures or [], dim, reverse)


def no_sleep(seconds: float) -> None:
    pass


def test_batches_respect_batch_size() -> None:
    client = FakeClient()
    texts = [f"chunk {i}" for i in range(10)]
    vectors = embed_texts(texts, batch_size=4, client=client, sleep=no_sleep)
    assert [len(call) for call in client.embeddings.calls] == [4, 4, 2]
    assert len(vectors) == 10


def test_preserves_input_order() -> None:
    client = FakeClient(reverse=True)
    texts = ["a", "bb", "ccc", "dddd", "eeeee"]
    vectors = embed_texts(texts, batch_size=2, client=client, sleep=no_sleep)
    assert vectors == [fake_vector(t) for t in texts]


def test_retries_rate_limit_then_succeeds() -> None:
    waits: list[float] = []
    client = FakeClient(failures=[rate_limit_error(), rate_limit_error()])
    vectors = embed_texts(["respirator"], client=client, sleep=waits.append)
    assert vectors == [fake_vector("respirator")]
    assert len(client.embeddings.calls) == 3
    assert len(waits) == 2
    assert 0 <= waits[0] <= 1 and 0 <= waits[1] <= 2  # full jitter: uniform(0, base * 2 ** attempt)


def test_does_not_retry_auth_error() -> None:
    waits: list[float] = []
    client = FakeClient(failures=[auth_error()])
    with pytest.raises(openai.AuthenticationError):
        embed_texts(["respirator"], client=client, sleep=waits.append)
    assert len(client.embeddings.calls) == 1
    assert waits == []


def test_gives_up_after_max_retries() -> None:
    waits: list[float] = []
    client = FakeClient(failures=[rate_limit_error() for _ in range(10)])
    with pytest.raises(EmbeddingError, match="after 3 attempts") as excinfo:
        embed_texts(["respirator"], max_retries=2, client=client, sleep=waits.append)
    assert isinstance(excinfo.value.__cause__, openai.RateLimitError)
    assert len(client.embeddings.calls) == 3
    assert len(waits) == 2


def test_rejects_wrong_dimension() -> None:
    client = FakeClient(dim=1536)
    with pytest.raises(EmbeddingError, match="expected dimension 768, got 1536"):
        embed_texts(["respirator"], client=client, sleep=no_sleep)


def test_rejects_empty_text() -> None:
    client = FakeClient()
    with pytest.raises(ValueError, match="cannot embed empty text"):
        embed_texts(["respirator", "   "], client=client, sleep=no_sleep)
    assert client.embeddings.calls == []


def test_cosine_similarity_basics() -> None:
    assert cosine_similarity([1, 2, 2], [2, 1, 2]) == pytest.approx(8 / 9)  # the worked example
    assert cosine_similarity([1, 0, 1], [1, 1, 0]) == pytest.approx(0.5)
    assert cosine_similarity([3, 4], [6, 8]) == pytest.approx(1.0)  # length does not matter
    assert cosine_similarity([1, 0], [0, 1]) == pytest.approx(0.0)
    assert cosine_similarity([1, 0], [-1, 0]) == pytest.approx(-1.0)
    assert cosine_similarity([1, 1], [1, 0]) == pytest.approx(1 / math.sqrt(2))
    with pytest.raises(ValueError):
        cosine_similarity([1, 2, 3], [1, 2])
    with pytest.raises(ValueError):
        cosine_similarity([0, 0], [1, 0])


def test_retry_after_header_is_used() -> None:
    waits: list[float] = []
    client = FakeClient(failures=[rate_limit_error(retry_after="3")])
    vectors = embed_texts(["torque wrench calibration"], client=client, sleep=waits.append)
    assert len(vectors) == 1
    assert waits == [3.0]
    assert len(client.embeddings.calls) == 2
