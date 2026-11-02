import os
from pathlib import Path

os.environ["LLM_BASE_URL"] = "http://fake-gateway.invalid/v1"   # tests must never reach a real gateway
os.environ["LLM_API_KEY"] = "sk-test-not-real"                  # dummy value, not a secret
os.environ["JWT_SECRET"] = "test-only-jwt-secret-not-used-anywhere-else"  # tokens made by the tests
# tiktoken's cl100k_base file ships with the tests, so counting tokens never downloads it
os.environ["TIKTOKEN_CACHE_DIR"] = str(Path(__file__).parent / "fixtures" / "tiktoken")

import hashlib  # noqa: E402
import math  # noqa: E402
import re  # noqa: E402
from collections.abc import Callable, Iterator  # noqa: E402
from typing import Any  # noqa: E402
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import Engine, create_engine, select, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.api.search import get_embedder  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Chunk, Conversation, Document, KnowledgeBase, Message, User  # noqa: E402
from app.schemas import SearchHit  # noqa: E402
from app.services import llm as llm_module  # noqa: E402
from app.services.ingestion import jobs  # noqa: E402
from app.services.llm import ChatResult, StreamChunk, ToolCall, Usage, get_llm  # noqa: E402
from app.services.retrieval import vector  # noqa: E402
from app.services.security import rbac  # noqa: E402
from app.services.security.auth import create_access_token, get_current_user, get_optional_user  # noqa: E402
from app.services.security.ratelimit import limiter  # noqa: E402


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
    """Request headers that identify `user`: a bearer token signed with the test JWT_SECRET (Session 9)."""
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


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


# ---------------------------------------------------------------------------
# Session 9: seeded users, knowledge bases, indexed documents, tokens, a fake embedder and uploads.
# ---------------------------------------------------------------------------
SEED_DIR = Path(__file__).resolve().parents[2] / "data" / "seed"
DIM = 768
_STOPWORDS = set("a an and are as at be by can do for from has have how i if in is it its my of on or our that the "
                 "their this to was we what when which who will with you your".split())


def fake_embed(texts: list[str]) -> list[list[float]]:
    """Word-based fake embeddings: texts that share words get nearby vectors. No gateway call."""
    vectors = []
    for text_ in texts:
        vec = [0.0] * DIM
        for word in re.findall(r"[a-z0-9]+", text_.lower()):
            if word not in _STOPWORDS:
                digest = hashlib.blake2b(word.encode(), digest_size=8).digest()
                vec[int.from_bytes(digest[:4], "little") % DIM] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(sum(x * x for x in vec)) or 1.0
        vectors.append([x / norm for x in vec] if any(vec) else [1.0] + [0.0] * (DIM - 1))
    return vectors


@pytest.fixture(autouse=True)
def reset_limiter() -> None:
    """Session 10: the rate limiter counts in memory; every test starts with empty buckets."""
    limiter.reset()


@pytest.fixture(autouse=True)
def fake_embedder(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[list[str]], list[list[float]]]]:
    """Every test: vector.search(), the search API and the ingestion job embed with fake_embed, never the gateway."""
    monkeypatch.setattr(vector, "embed_texts", fake_embed)
    monkeypatch.setattr(jobs, "embed_texts", fake_embed, raising=False)
    app.dependency_overrides[get_embedder] = lambda: fake_embed
    yield fake_embed
    app.dependency_overrides.pop(get_embedder, None)


@pytest.fixture
def users(db: Session) -> dict[str, User]:
    """The five seed accounts from data/seed/users.sql. Keys: admin, editor, employee, employee2, it_employee."""
    db.execute(text((SEED_DIR / "users.sql").read_text(encoding="utf-8")))
    rows = db.scalars(select(User).where(User.email.like("%@meridian.example"))).all()
    by_email = {u.email: u for u in rows}
    return {
        "admin": by_email["admin@meridian.example"],
        "editor": by_email["editor@meridian.example"],
        "employee": by_email["employee@meridian.example"],
        "employee2": by_email["employee2@meridian.example"],
        "it_employee": by_email["it.employee@meridian.example"],
    }


@pytest.fixture
def kbs(db: Session) -> dict[str, KnowledgeBase]:
    """The four seeded knowledge bases by name: General, Products, Operations, IT-Restricted."""
    return {kb.name: kb for kb in db.scalars(select(KnowledgeBase))}


@pytest.fixture
def auth_headers() -> Callable[[User], dict[str, str]]:
    """auth_headers(user) -> {"Authorization": "Bearer <valid token>"} (the same helper as as_user)."""
    return as_user


IndexedDoc = Callable[..., Document]
DEFAULT_DOC_TEXT = "First paragraph of a synthetic test document.\n\nSecond paragraph of the same document."


@pytest.fixture
def indexed_doc(db: Session, kbs: dict[str, KnowledgeBase]) -> IndexedDoc:
    """indexed_doc(kb_name, text=..., filename=None, status="indexed") -> a Document with one chunk per paragraph
    of text (two by default), embedded with fake_embed."""

    def _make(kb_name: str, text: str = DEFAULT_DOC_TEXT, filename: str | None = None,
              status: str = "indexed") -> Document:
        kb = kbs[kb_name]
        doc = Document(kb_id=kb.id, filename=filename or f"doc-{uuid4().hex[:8]}.txt", mime_type="text/plain",
                       sha256=hashlib.sha256(f"{text}{uuid4()}".encode()).hexdigest(), status=status)
        db.add(doc)
        db.flush()
        parts = [p.strip() for p in text.split("\n\n") if p.strip()]
        for index, (part, vec) in enumerate(zip(parts, fake_embed(parts), strict=True)):
            db.add(Chunk(document_id=doc.id, kb_id=kb.id, chunk_index=index, content=part,
                         token_count=len(part.split()), page_start=None, page_end=None, embedding=vec))
        db.flush()
        return doc

    return _make


@pytest.fixture
def upload_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Uploaded files go to a temporary folder instead of backend/data/uploads."""
    monkeypatch.setattr(get_settings(), "upload_dir", tmp_path)
    return tmp_path


@pytest.fixture
def background_db(db: Session, monkeypatch: pytest.MonkeyPatch) -> Session:
    """The ingestion job opens its own SessionLocal(); here that session joins the test transaction, so the job
    sees the rows the request wrote and everything is rolled back after the test."""

    def session_factory() -> Session:
        return Session(bind=db.connection(), join_transaction_mode="create_savepoint", expire_on_commit=False)

    monkeypatch.setattr(jobs, "SessionLocal", session_factory, raising=False)
    return db


@pytest.fixture
def fake_user(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., User]]:
    """For API tests without users in a database: fake_user(allowed_kb_ids, role="admin") signs in an unsaved user
    (get_current_user is overridden) whose readable knowledge bases are exactly `allowed_kb_ids`."""

    def _sign_in(allowed_kb_ids: list[UUID], role: str = "admin", department: str | None = None) -> User:
        user = User(id=uuid4(), email="fake.user@meridian.example", password_hash="-", role=role, department=department)
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_optional_user] = lambda: user
        monkeypatch.setattr(rbac, "allowed_kb_ids", lambda _user, _db: list(allowed_kb_ids))
        return user

    yield _sign_in
    app.dependency_overrides.pop(get_current_user, None)
    app.dependency_overrides.pop(get_optional_user, None)
