from typing import Literal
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
    filename: str
    page_start: int | None   # None for DOCX, TXT and CSV
    page_end: int | None
    section: str | None
    content: str
    score: float             # similarity = 1 - cosine distance


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=2000, examples=["protecting your lungs on a dusty site"])
    kb_id: UUID
    mode: Literal["vector", "keyword", "hybrid"] = "vector"
    top_k: int = Field(default=5, ge=1, le=50)
    filters: SearchFilters | None = None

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
