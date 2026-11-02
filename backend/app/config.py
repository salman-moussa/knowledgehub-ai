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
    # Live data tools (Session 8): the read-only role and the Meridian Shipping API (test values from .env.example)
    readonly_database_url: str = "postgresql+psycopg://kh_readonly:kh_readonly@localhost:5432/knowledgehub"
    shipping_api_url: str = "http://localhost:8090"
    shipping_api_key: str = "test-shipping-key"
    shipping_chaos: bool = False  # development only: adds chaos=1 to every shipping call
    # Authentication and uploads (Session 9). JWT_SECRET has no default: generate one for your .env.
    jwt_secret: SecretStr
    jwt_expire_minutes: int = 60
    max_upload_mb: int = 20
    upload_dir: Path = Path("data/uploads")  # relative to backend/; uploaded files are stored as <document id><ext>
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
    # Security (Session 10): chat requests per user, shared by /api/chat/stream and conversation messages
    rate_limit_chat: str = "20/minute"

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
