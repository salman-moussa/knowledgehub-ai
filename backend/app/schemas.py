from typing import Literal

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
        # TODO(lab-01): raise ValueError("content must not be blank") if value is only whitespace
        ...


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[ChatMessageIn] = Field()  # TODO(lab-01): between 1 and MAX_MESSAGES items
    temperature: float | None = Field(default=None)  # TODO(lab-01): between 0.0 and 1.0

    @model_validator(mode="after")
    def last_message_is_user(self) -> "ChatRequest":
        # TODO(lab-01): raise ValueError("the last message must have role 'user'") otherwise
        ...


class UsageOut(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ChatResponse(BaseModel):
    reply: str
    usage: UsageOut
