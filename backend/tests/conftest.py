import os
from pathlib import Path

os.environ["LLM_BASE_URL"] = "http://fake-gateway.invalid/v1"   # tests must never reach a real gateway
os.environ["LLM_API_KEY"] = "sk-test-not-real"                  # dummy value, not a secret
# tiktoken's cl100k_base file ships with the tests, so counting tokens never downloads it
os.environ["TIKTOKEN_CACHE_DIR"] = str(Path(__file__).parent / "fixtures" / "tiktoken")

from collections.abc import Callable, Iterator  # noqa: E402
from uuid import NAMESPACE_URL, UUID, uuid5  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.schemas import SearchHit  # noqa: E402
from app.services.llm import ChatResult, StreamChunk, Usage, get_llm  # noqa: E402


class FakeLLM:
    """Stands in for LLMService. Set .reply, .tokens, .error or .stream_error_at before sending a request."""

    def __init__(self) -> None:
        self.reply = "Hello from the fake model."
        self.error: Exception | None = None
        self.calls: list[list[dict[str, str]]] = []
        self.temperatures: list[float] = []
        self.tokens: list[str] = ["Hello", " from the", " fake model."]
        self.stream_error_at: int | None = None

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

    def stream_chat(self, messages: list[dict[str, str]], temperature: float = 0.2) -> Iterator[StreamChunk]:
        """Yield .tokens one by one. With .error set, raise it at index .stream_error_at (or before the first token)."""
        self.calls.append(list(messages))
        self.temperatures.append(temperature)
        for index, token in enumerate(self.tokens):
            if self.error is not None and index == (self.stream_error_at or 0):
                raise self.error
            yield StreamChunk(text=token)
        if self.error is not None:  # stream_error_at beyond the last token
            raise self.error
        yield StreamChunk(finish_reason="stop")
        yield StreamChunk(usage=Usage(prompt_tokens=12, completion_tokens=8, total_tokens=20))


@pytest.fixture
def fake_llm() -> Iterator[FakeLLM]:
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    yield fake
    app.dependency_overrides.clear()


@pytest.fixture
def client(fake_llm: FakeLLM) -> TestClient:
    return TestClient(app)


MakeHit = Callable[..., SearchHit]


@pytest.fixture
def make_hit() -> MakeHit:
    """Build a SearchHit without a database: make_hit(chunk_id, filename, page_start, section=..., score=...).

    The same filename always gets the same document_id. The default content is different for every chunk_id.
    """

    def _make(chunk_id: int, filename: str = "doc.pdf", page_start: int | None = 1, *, page_end: int | None = None,
              section: str | None = None, content: str | None = None, score: float = 0.8) -> SearchHit:
        return SearchHit(
            chunk_id=chunk_id,
            document_id=uuid5(NAMESPACE_URL, filename),
            filename=filename,
            page_start=page_start,
            page_end=page_end if page_end is not None else page_start,
            section=section,
            content=content if content is not None else f"Fact {chunk_id} from {filename}.",
            score=score,
        )

    return _make


# ---------------------------------------------------------------------------
# Database fixtures (tests marked @pytest.mark.db). They use a separate database, <name>_test, on the server
# from DATABASE_URL: dropped, re-created and migrated once per test run. Your development data is never touched.
# ---------------------------------------------------------------------------
TEST_DB_SUFFIX = "_test"
ALEMBIC_DIR = Path(__file__).resolve().parents[1] / "alembic"


@pytest.fixture(scope="session")
def db_engine() -> Iterator[Engine]:
    url = make_url(get_settings().database_url)
    test_url = url.set(database=f"{url.database}{TEST_DB_SUFFIX}")
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{test_url.database}" WITH (FORCE)'))
            conn.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    except OperationalError as exc:
        reason = str(exc.orig).strip().splitlines()[-1]
        pytest.fail(
            f"Cannot use PostgreSQL at {url.host}:{url.port} ({reason}). "
            "Start it with `docker compose up -d db` and check DATABASE_URL.",
            pytrace=False,
        )
    finally:
        admin.dispose()

    engine = create_engine(test_url)
    cfg = Config()
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
    yield engine
    engine.dispose()


@pytest.fixture
def db_session(db_engine: Engine) -> Iterator[Session]:
    """A session inside a transaction that is rolled back after the test. commit() only ends a savepoint."""
    with db_engine.connect() as conn:
        outer = conn.begin()
        session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
        try:
            yield session
        finally:
            session.close()
            outer.rollback()


@pytest.fixture
def kb_general(db_session: Session) -> UUID:
    """Id of the General knowledge base (seeded by migration 0002)."""
    return db_session.execute(text("SELECT id FROM knowledge_bases WHERE name = 'General'")).scalar_one()
