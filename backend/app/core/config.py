"""Application settings. All values come from environment variables / .env; no secrets in code."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent
DEV_JWT_SECRET = "dev-only-change-me-please-32bytes-minimum!!"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_prefix="STRATUM_",
        extra="ignore",
    )

    environment: str = Field(default="development", description="development | test | production")
    database_url: str = "postgresql+psycopg://localhost:5432/stratum"
    test_database_url: str = "postgresql+psycopg://localhost:5432/stratum_test"

    # Auth
    jwt_secret: str = Field(default=DEV_JWT_SECRET, min_length=16)  # empty/short secrets rejected in every environment
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: str | None = None
    login_rate_limit_per_minute: int = 20

    # Storage
    storage_dir: str = str(BACKEND_DIR / "var" / "storage")
    max_upload_mb: int = 50
    max_workbook_cells: int = 2_000_000
    max_archive_expansion_ratio: int = 100

    # Background worker
    run_worker: bool = True
    worker_poll_seconds: float = 1.0

    # LLM gateway (provider-neutral). Keys are read from env only.
    llm_default_provider: str | None = None  # e.g. "openai", "anthropic", "azure_openai", "gemini", "openai_compatible", "bedrock"
    llm_economical_model: str | None = None
    llm_strong_model: str | None = None
    llm_allow_confidential: bool = False  # data-handling approval for sending account data to the provider
    llm_run_budget_usd: float = 2.0
    llm_timeout_seconds: float = 60.0
    openai_api_key: str | None = Field(default=None, validation_alias="OPENAI_API_KEY")
    anthropic_api_key: str | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    azure_openai_api_key: str | None = Field(
        default=None, validation_alias=AliasChoices("AZURE_OPENAI_API_KEY", "OPENAI_API_KEY"),
        description="Azure Cognitive Services / Azure OpenAI key. OPENAI_API_KEY is accepted so the SEAL Azure VM .env can be reused. Never commit it.",
    )
    azure_openai_endpoint: str | None = Field(
        default=None, validation_alias=AliasChoices("AZURE_OPENAI_ENDPOINT", "OPENAI_BASE_URL"),
        description="Azure resource root (https://<resource>.cognitiveservices.azure.com) or the OpenAI-compatible base (.../openai/v1).",
    )
    gemini_api_key: str | None = Field(default=None, validation_alias="GEMINI_API_KEY")
    openai_compatible_base_url: str | None = Field(
        default=None, validation_alias=AliasChoices("STRATUM_OPENAI_COMPATIBLE_BASE_URL", "OPENAI_BASE_URL"),
        description="OpenAI-compatible base URL. On the SEAL Azure VM this is https://exxondemofdr.cognitiveservices.azure.com/openai/v1.",
    )
    openai_compatible_api_key: str | None = Field(
        default=None, validation_alias=AliasChoices("STRATUM_OPENAI_COMPATIBLE_API_KEY", "OPENAI_API_KEY", "AZURE_OPENAI_API_KEY"),
    )
    openai_model: str | None = Field(
        default=None, validation_alias=AliasChoices("OPENAI_MODEL", "STRATUM_OPENAI_MODEL"),
        description="Deployment name used for both LLM tiers when STRATUM_LLM_*_MODEL is unset. On the SEAL Azure resource this is gpt-5-mini.",
    )

    # Embeddings
    embedding_provider: str = "hashing"  # "hashing" (local lexical, deterministic) | "openai"
    embedding_model: str = "text-embedding-3-small"

    # External research / URL fetching
    allow_url_fetch: bool = True
    url_fetch_max_bytes: int = 5_000_000
    url_fetch_timeout_seconds: float = 15.0
    research_search_provider: str | None = None  # not configured by default

    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    expose_api_docs: bool | None = None  # default: exposed outside production, hidden in production

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def production_problems(self) -> list[str]:
        """Configuration that must never reach production. Startup is refused when any is present."""
        problems = []
        if self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32:
            problems.append("STRATUM_JWT_SECRET must be set to a random value of at least 32 characters")
        if self.bootstrap_admin_password and len(self.bootstrap_admin_password) < 14:
            problems.append("STRATUM_BOOTSTRAP_ADMIN_PASSWORD must be at least 14 characters (or unset after first start)")
        if any("localhost" in o or "127.0.0.1" in o for o in self.cors_origins):
            problems.append("STRATUM_CORS_ORIGINS must list the production frontend origin(s), not localhost")
        if "localhost" in self.database_url and "sslmode" not in self.database_url:
            problems.append("STRATUM_DATABASE_URL points at localhost without sslmode; use the managed PostgreSQL URL")
        return problems

    def resolved_llm_provider(self) -> str | None:
        """Explicit STRATUM_LLM_DEFAULT_PROVIDER, otherwise Azure/OpenAI-compatible URL from the SEAL-style .env."""
        if self.llm_default_provider:
            return self.llm_default_provider
        if self.openai_compatible_base_url:
            return "openai_compatible"
        if self.azure_openai_endpoint and (self.azure_openai_api_key or self.openai_api_key):
            return "azure_openai"
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
