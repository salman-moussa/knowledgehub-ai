from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_MESSAGES = 30
MAX_CHARS = 8000


class ChatMessageIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_CHARS)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be blank")
        return value


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessageIn] = Field(min_length=1, max_length=MAX_MESSAGES)
    temperature: float | None = Field(default=None, ge=0.0, le=1.0)
    kb_id: UUID | None = None  # RAG mode in /api/chat/stream (Session 5); ignored by /api/chat

    @model_validator(mode="after")
    def last_message_is_user(self) -> "ChatRequest":
        if self.messages[-1].role != "user":
            raise ValueError("the last message must have role 'user'")
        return self


class UsageOut(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ChatResponse(BaseModel):
    reply: str
    usage: UsageOut


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(min_length=1, max_length=500, examples=["data/corpus/meridian/hr/remote_work_policy.txt"])
    kb_name: str = Field(min_length=1, max_length=100, examples=["General"])


class IngestResponse(BaseModel):
    document_id: UUID
    filename: str
    status: str  # "indexed", "failed" or "unchanged"
    chunk_count: int
    error: str | None


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filenames: list[str] | None = Field(default=None, max_length=20)


class SearchHit(BaseModel):
    chunk_id: int
    document_id: UUID
    kb_id: UUID | None = None  # Session 9: the knowledge base of the chunk (select c.kb_id in the search SQL)
    filename: str
    page_start: int | None   # None for DOCX, TXT and CSV
    page_end: int | None
    section: str | None
    content: str
    score: float             # vector: similarity = 1 - cosine distance; keyword: ts_rank_cd; hybrid: RRF score
    vector_score: float | None = None   # similarity from vector search (the RAG gate uses it), None if not found
    vector_rank: int | None = None      # 1 = best in the vector list, None if not in it
    keyword_rank: int | None = None     # 1 = best in the keyword list, None if not in it


class RetrievalConfig(BaseModel):
    """One retrieval configuration (Lab 06): eval/configs/*.json, the eval runner and hybrid.retrieve()."""

    model_config = ConfigDict(extra="forbid")

    squad: str = Field(default="default", min_length=1, max_length=40)
    mode: Literal["vector", "keyword", "hybrid"] = "vector"
    chunk_profile: Literal["c300", "c600", "c900"] = "c600"
    candidate_k: int = Field(default=20, ge=10, le=50)      # hits per retriever before fusion
    w_vector: float = Field(default=1.0, ge=0.0, le=3.0)
    w_keyword: float = Field(default=1.0, ge=0.0, le=3.0)
    keyword_match: Literal["any", "all"] = "any"
    rerank: bool = False                                    # Advanced only (Prompt F.3)


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000, examples=["protecting your lungs on a dusty site"])
    kb_id: UUID
    mode: Literal["vector", "keyword", "hybrid"] = "vector"
    top_k: int = Field(default=5, ge=1, le=50)
    filters: SearchFilters | None = None  # vector mode only
    # Session 6 (Prompt F.1): used by keyword and hybrid mode, ignored by the modes that do not use them
    keyword_match: Literal["any", "all"] = "any"
    candidate_k: int = Field(default=20, ge=10, le=50)
    w_vector: float = Field(default=1.0, ge=0.0, le=3.0)
    w_keyword: float = Field(default=1.0, ge=0.0, le=3.0)

    @field_validator("query")
    @classmethod
    def query_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be blank")
        return value


class SearchResultItem(SearchHit):
    rank: int  # 1 = best match


class SearchResponse(BaseModel):
    query: str
    kb_id: UUID
    mode: str
    top_k: int
    latency_ms: int
    results: list[SearchResultItem]


class Citation(BaseModel):
    n: int                   # the source number in the context, as written in the answer: [n]
    document_id: UUID
    filename: str
    page_start: int | None   # None for DOCX, TXT and CSV
    page_end: int | None
    chunk_id: int
    snippet: str             # at most 200 characters of the chunk
    verified: bool | None = None  # Session 10 (P5): the cited text supports the sentence; None = not checked


class RagAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=2000,
                          examples=["How many unused annual leave days can I carry over to next year?"])
    kb_id: UUID
    top_k: int | None = Field(default=None, ge=1, le=50)  # None = settings.rag_top_k
    debug: bool = False  # honoured only when APP_ENV=development

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value


class RagDebugHit(BaseModel):
    chunk_id: int
    filename: str
    page_start: int | None
    score: float                       # retrieval score (RRF with hybrid retrieval, Session 6)
    vector_score: float | None = None  # similarity used by the low_score gate


class RagDebug(BaseModel):
    prompt_version: str
    top_k: int
    hits: list[RagDebugHit]
    context_sources: list[int]
    context_tokens: int
    skipped_duplicates: int
    skipped_budget: int
    raw_answer: str | None  # the model reply before citation validation; None when the model was not called


class RagAnswerResponse(BaseModel):
    answer: str
    citations: list[Citation]
    abstained: bool
    reason: str  # answered, low_score, no_context, model_not_found or no_valid_citation
    usage: UsageOut | None  # None when the model was not called
    cost_usd: float
    latency_ms: int
    guard_flags: list[str] = []  # Session 10: what the output filter removed, for example ["contact_removed"]
    debug: RagDebug | None = None


# Conversations (Session 7, Prompt F1)
class ConversationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kb_id: UUID
    title: str | None = Field(default=None, max_length=200)


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kb_id: UUID
    title: str | None
    updated_at: datetime


class MessageIn(BaseModel):
    """Only the new message. History is loaded from the database, never taken from the client."""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=MAX_CHARS)

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be blank")
        return value


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: Literal["user", "assistant", "tool"]
    content: str
    rewritten_query: str | None
    citations: list[Citation] | None
    tool_calls: list[dict[str, Any]] | None = None  # Session 8: {"id", "name", "arguments", "ok", "error", "iteration"}
    created_at: datetime


# ---------------------------------------------------------------------------
# Session 9: login, users and knowledge bases
# ---------------------------------------------------------------------------
class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    role: str
    department: str | None


class KnowledgeBaseCreate(BaseModel):
    """POST /api/kbs (admin): the capstone's scratch knowledge base for the acceptance tests (Document 7, 3.2)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    allowed_roles: list[Literal["admin", "editor", "employee"]] = []
    allowed_departments: list[str] = Field(default=[], max_length=20)

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("name must not be blank")
        return value.strip()


class KnowledgeBaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None


class DocumentOut(BaseModel):
    """One document of a knowledge base (upload response and GET /api/kbs/{id}/documents)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kb_id: UUID
    filename: str
    mime_type: str
    version: int
    status: Literal["pending", "processing", "indexed", "failed", "deleted"]
    error: str | None
    page_count: int | None
    created_at: datetime
    indexed_at: datetime | None
    supersedes_id: UUID | None = None
    is_latest: bool = True  # derived in the document list: False once a newer version is indexed ("superseded")


# Usage and cost (Session 10, Prompt F.1). Aggregates only: no message content, no questions, no KB names.
class UsageTotals(BaseModel):
    requests: int
    tokens_in: int
    tokens_out: int
    cost_usd: float          # estimated from PRICE_*_PER_MTOK; the gateway report is authoritative
    latency_ms_avg: float
    latency_ms_p95: float


class UsageRow(UsageTotals):
    day: date                # calendar day in UTC
    user_id: UUID
    email: str


class UsageReport(BaseModel):
    from_date: date
    to_date: date
    rows: list[UsageRow]     # newest day first, then highest cost
    totals: UsageTotals
    note: str
