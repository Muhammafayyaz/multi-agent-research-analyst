"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _mask_secret(value: str | None) -> str:
    """Return a masked representation of a secret for safe logging."""
    if not value:
        return "NOT SET"
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}...{value[-4:]}"


class Settings(BaseSettings):
    """Typed runtime configuration for the Multi-Agent Research Analyst."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # LLM Providers
    OPENAI_API_KEY: str | None = Field(
        default=None, description="Primary OpenAI API key"
    )
    ANTHROPIC_API_KEY: str | None = Field(
        default=None, description="Optional Anthropic key for tertiary fallback"
    )
    MODEL_NAME: str = Field(default="gpt-4o", description="Primary LLM model")
    FALLBACK_MODEL: str = Field(
        default="gpt-4o-mini", description="Secondary fallback LLM model"
    )
    TERTIARY_MODEL: str = Field(
        default="claude-3-5-haiku-latest",
        description="Tertiary fallback LLM model when ANTHROPIC_API_KEY is configured",
    )

    # Firecrawl
    FIRECRAWL_API_KEY: str | None = Field(default=None, description="Firecrawl API key")
    FIRECRAWL_TIMEOUT: int = Field(default=30, ge=5, le=120)

    # Langfuse Observability
    LANGFUSE_PUBLIC_KEY: str | None = Field(
        default=None, description="Langfuse public key"
    )
    LANGFUSE_SECRET_KEY: str | None = Field(
        default=None, description="Langfuse secret key"
    )
    LANGFUSE_HOST: str = Field(default="https://cloud.langfuse.com")

    # Persistence / Checkpointer
    DATABASE_URL: str = Field(
        default="sqlite:///./checkpoints.db",
        description="Checkpointer connection URI (sqlite:///... or postgresql://...)",
    )

    # Execution & Budgets
    MAX_ITERATIONS: int = Field(default=2, ge=1, le=5)
    MAX_TOKENS_PER_RUN: int = Field(default=50000, ge=1000)

    # Runtime & API
    ENVIRONMENT: str = Field(default="dev")
    LOG_LEVEL: str = Field(default="INFO")
    API_HOST: str = Field(default="0.0.0.0")
    API_PORT: int = Field(default=8000)
    API_BASE_URL: str = Field(default="http://localhost:8000")

    def masked_summary(self) -> dict[str, object]:
        """Return a safe, secret-masked configuration summary."""
        return {
            "ENVIRONMENT": self.ENVIRONMENT,
            "LOG_LEVEL": self.LOG_LEVEL,
            "OPENAI_API_KEY": _mask_secret(self.OPENAI_API_KEY),
            "ANTHROPIC_API_KEY": _mask_secret(self.ANTHROPIC_API_KEY),
            "FIRECRAWL_API_KEY": _mask_secret(self.FIRECRAWL_API_KEY),
            "LANGFUSE_PUBLIC_KEY": _mask_secret(self.LANGFUSE_PUBLIC_KEY),
            "LANGFUSE_SECRET_KEY": _mask_secret(self.LANGFUSE_SECRET_KEY),
            "LANGFUSE_HOST": self.LANGFUSE_HOST,
            "DATABASE_URL": self.DATABASE_URL,
            "MODEL_NAME": self.MODEL_NAME,
            "FALLBACK_MODEL": self.FALLBACK_MODEL,
            "TERTIARY_MODEL": self.TERTIARY_MODEL,
            "MAX_ITERATIONS": self.MAX_ITERATIONS,
            "MAX_TOKENS_PER_RUN": self.MAX_TOKENS_PER_RUN,
            "FIRECRAWL_TIMEOUT": self.FIRECRAWL_TIMEOUT,
            "API_BASE_URL": self.API_BASE_URL,
        }


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
