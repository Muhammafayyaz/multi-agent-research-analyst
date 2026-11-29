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

    # ── LLM Provider selection ─────────────────────────────────────────────────
    LLM_PROVIDER: str = Field(
        default="openai",
        description="Active LLM provider: openai | openai_compatible | ollama | gemini",
    )

    # OpenAI (default)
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

    # OpenAI-Compatible endpoint (Groq, Together AI, DeepSeek, LM Studio, etc.)
    OPENAI_COMPATIBLE_BASE_URL: str | None = Field(
        default=None,
        description="Base URL for any OpenAI-compatible endpoint, e.g. https://api.groq.com/openai/v1",
    )
    OPENAI_COMPATIBLE_API_KEY: str | None = Field(
        default=None, description="API key for the OpenAI-compatible provider"
    )
    OPENAI_COMPATIBLE_MODEL: str = Field(
        default="llama3-8b-8192",
        description="Model name for the OpenAI-compatible provider",
    )

    # Ollama (local)
    OLLAMA_BASE_URL: str = Field(
        default="http://localhost:11434",
        description="Ollama server base URL (OpenAI-compat API available at /v1)",
    )
    OLLAMA_MODEL: str = Field(
        default="llama3.2",
        description="Ollama model tag, e.g. llama3.2, mistral, phi3",
    )

    # Google Gemini
    GOOGLE_API_KEY: str | None = Field(
        default=None, description="Google AI / Gemini API key"
    )
    GEMINI_MODEL: str = Field(
        default="gemini-2.0-flash",
        description="Gemini model identifier, e.g. gemini-2.0-flash, gemini-1.5-pro",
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
            # ── LLM provider ────────────────────────────────────────────────
            "LLM_PROVIDER": self.LLM_PROVIDER,
            "OPENAI_API_KEY": _mask_secret(self.OPENAI_API_KEY),
            "ANTHROPIC_API_KEY": _mask_secret(self.ANTHROPIC_API_KEY),
            "MODEL_NAME": self.MODEL_NAME,
            "FALLBACK_MODEL": self.FALLBACK_MODEL,
            "TERTIARY_MODEL": self.TERTIARY_MODEL,
            # OpenAI-Compatible
            "OPENAI_COMPATIBLE_BASE_URL": self.OPENAI_COMPATIBLE_BASE_URL or "NOT SET",
            "OPENAI_COMPATIBLE_API_KEY": _mask_secret(self.OPENAI_COMPATIBLE_API_KEY),
            "OPENAI_COMPATIBLE_MODEL": self.OPENAI_COMPATIBLE_MODEL,
            # Ollama
            "OLLAMA_BASE_URL": self.OLLAMA_BASE_URL,
            "OLLAMA_MODEL": self.OLLAMA_MODEL,
            # Google Gemini
            "GOOGLE_API_KEY": _mask_secret(self.GOOGLE_API_KEY),
            "GEMINI_MODEL": self.GEMINI_MODEL,
            # ── Other ────────────────────────────────────────────────────────
            "FIRECRAWL_API_KEY": _mask_secret(self.FIRECRAWL_API_KEY),
            "LANGFUSE_PUBLIC_KEY": _mask_secret(self.LANGFUSE_PUBLIC_KEY),
            "LANGFUSE_SECRET_KEY": _mask_secret(self.LANGFUSE_SECRET_KEY),
            "LANGFUSE_HOST": self.LANGFUSE_HOST,
            "DATABASE_URL": self.DATABASE_URL,
            "MAX_ITERATIONS": self.MAX_ITERATIONS,
            "MAX_TOKENS_PER_RUN": self.MAX_TOKENS_PER_RUN,
            "FIRECRAWL_TIMEOUT": self.FIRECRAWL_TIMEOUT,
            "API_BASE_URL": self.API_BASE_URL,
        }


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
