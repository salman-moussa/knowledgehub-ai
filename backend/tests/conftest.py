import os
from pathlib import Path

os.environ["LLM_BASE_URL"] = "http://fake-gateway.invalid/v1"   # tests must never reach a real gateway
os.environ["LLM_API_KEY"] = "sk-test-not-real"                  # dummy value, not a secret
# tiktoken's cl100k_base file ships with the tests, so counting tokens never downloads it
os.environ["TIKTOKEN_CACHE_DIR"] = str(Path(__file__).parent / "fixtures" / "tiktoken")

from collections.abc import Callable, Iterator  # noqa: E402
from typing import Any  # noqa: E402
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Conversation, Message, User  # noqa: E402
from app.schemas import SearchHit  # noqa: E402
from app.services import llm as llm_module  # noqa: E402
from app.services.llm import ChatResult, StreamChunk, ToolCall, Usage, get_llm  # noqa: E402


class FakeLLM:
    """Stands in for LLMService. Set .reply, .tokens, .error or .stream_error_at before sending a request.

    Tools (Session 8): every chat() call that offers tools takes the next list from .tool_rounds and returns those
    tool calls (no text); when .tool_rounds is empty it returns .reply. .tools records the tools of every chat() call.
    """

    def __init__(self) -> None:
        self.reply = "Hello from the fake model."
        self.error: Exception | None = None
        self.calls: list[list[dict[str, str]]] = []
        self.temperatures: list[float] = []
        self.tokens: list[str] = ["Hello", " from the", " fake model."]
        self.stream_error_at: int | None = None
        self.tool_rounds: list[list[ToolCall]] = []
        self.tools: list[list[dict[str, Any]] | None] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        max_tokens: int | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> ChatResult:
        self.calls.append(list(messages))
        self.temperatures.append(temperature)
        self.tools.append(tools)
        if self.error is not None:
            raise self.error
        usage = Usage(prompt_tokens=12, completion_tokens=8, total_tokens=20)
        if tools and self.tool_rounds:
            return ChatResult(reply="", usage=usage, model="course-chat", latency_ms=5,
                              tool_calls=self.tool_rounds.pop(0))
        return ChatResult(reply=self.reply, usage=usage, model="course-chat", latency_ms=5)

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
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeLLM]:
    """Routes get it through Depends(get_llm); code outside a request (llm.chat(), rag.stream_answer) too."""
    fake = FakeLLM()
    app.dependency_overrides[get_llm] = lambda: fake
    monkeypatch.setattr(llm_module, "get_llm", lambda: fake)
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


@pytest.fixture
def db(db_session: Session) -> Iterator[Session]:
    """The test database session, also used by the app (get_db is overridden) so tests see what routes wrote."""
    app.dependency_overrides[get_db] = lambda: db_session
    yield db_session
    app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# Conversations (Session 7): users, conversations and the development identity header.
# ---------------------------------------------------------------------------
MakeUser = Callable[..., User]
MakeConversation = Callable[..., Conversation]


def as_user(user: User) -> dict[str, str]:
    """Request headers that identify `user` (development identity; Session 9 switches to a bearer token)."""
    return {"X-Dev-User": user.email}


@pytest.fixture
def make_user(db: Session) -> MakeUser:
    """make_user(role="employee", department="Sales") -> a new user with a unique email (no password)."""

    def _make(role: str = "employee", department: str | None = "Sales") -> User:
        user = User(email=f"user-{uuid4().hex[:8]}@meridian.example", password_hash="not-a-real-hash",
                    role=role, department=department)
        db.add(user)
        db.flush()
        return user

    return _make


@pytest.fixture
def make_conversation(db: Session, kb_general: UUID) -> MakeConversation:
    """make_conversation(owner) -> a General conversation that holds one stored user message."""

    def _make(owner: User, *, kb_id: UUID | None = None,
              content: str = "This is my secret question about salary bands.") -> Conversation:
        conversation = Conversation(user_id=owner.id, kb_id=kb_id or kb_general, title=content[:60])
        db.add(conversation)
        db.flush()
        db.add(Message(conversation_id=conversation.id, role="user", content=content))
        db.flush()
        return conversation

    return _make
