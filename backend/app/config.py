from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
# .env lives at the repository root, one level above backend/
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    llm_base_url: str
    llm_api_key: SecretStr
    chat_model: str = "course-chat"
    chat_model_strong: str = "course-chat-strong"
    embedding_model: str = "course-embed"
    embedding_dim: int = 768
    cors_origins: str = "http://localhost:5173"
    database_url: str = "postgresql+psycopg://kh:kh@localhost:5432/knowledgehub"
    max_upload_mb: int = 20
    log_level: str = "INFO"
    # RAG (Session 5)
    rag_top_k: int = 6                      # hits requested from retrieval
    rag_context_budget_tokens: int = 2500   # source text plus headers in one prompt
    rag_min_score: float = 0.35             # abstain without a model call below this similarity; calibrate it
    # Hypothetical prices in USD per million tokens, used only to compare runs (the gateway report is the truth)
    price_input_per_mtok: float = 0.10
    price_output_per_mtok: float = 0.40
    # Conversation memory (Session 7): the history window sent with each follow-up
    history_token_budget: int = 1500
    history_max_messages: int = 12

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment and .env


def __getattr__(name: str) -> Settings:
    """`from app.config import settings` works too: it returns the same cached object as get_settings()."""
    if name == "settings":
        return get_settings()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
