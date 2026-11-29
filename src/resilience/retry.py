"""Retry policies and multi-provider LLM fallback chains.

Supported providers (set via LLM_PROVIDER env var):
  openai            — OpenAI gpt-4o / gpt-4o-mini (default)
  openai_compatible — Any OpenAI-compatible endpoint (Groq, Together, DeepSeek, LM Studio…)
  ollama            — Local Ollama server (uses its built-in /v1 OpenAI-compat API)
  gemini            — Google Gemini via langchain-google-genai
"""

from collections.abc import Callable
from typing import Any, TypeVar

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    wait_random,
)

from src.config import Settings, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)
F = TypeVar("F", bound=Callable[..., Any])


def retry_policy(
    max_attempts: int = 3,
    retry_on: tuple[type[BaseException], ...] = (Exception,),
) -> Callable[[F], F]:
    """Return a tenacity retry decorator with exponential backoff + jitter."""
    return retry(
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential(multiplier=1, min=2, max=10) + wait_random(0, 1),
        retry=retry_if_exception_type(retry_on),
        reraise=True,
    )


# ── Provider-specific builders ────────────────────────────────────────────────


def _build_openai_models(cfg: Settings, temperature: float) -> list[Any]:
    """Return [primary, fallback] ChatOpenAI instances when OPENAI_API_KEY is set."""
    if not cfg.OPENAI_API_KEY:
        logger.warning("openai_provider_skipped", reason="OPENAI_API_KEY not set")
        return []
    from langchain_openai import ChatOpenAI

    return [
        ChatOpenAI(model=cfg.MODEL_NAME, api_key=cfg.OPENAI_API_KEY, temperature=temperature),
        ChatOpenAI(model=cfg.FALLBACK_MODEL, api_key=cfg.OPENAI_API_KEY, temperature=temperature),
    ]


def _build_openai_compatible_model(cfg: Settings, temperature: float) -> list[Any]:
    """Return a ChatOpenAI pointed at a custom base_url (Groq, Together, DeepSeek…)."""
    if not cfg.OPENAI_COMPATIBLE_BASE_URL:
        logger.warning(
            "openai_compatible_provider_skipped",
            reason="OPENAI_COMPATIBLE_BASE_URL not set",
        )
        return []
    if not cfg.OPENAI_COMPATIBLE_API_KEY:
        logger.warning(
            "openai_compatible_provider_skipped",
            reason="OPENAI_COMPATIBLE_API_KEY not set",
        )
        return []
    from langchain_openai import ChatOpenAI

    return [
        ChatOpenAI(
            model=cfg.OPENAI_COMPATIBLE_MODEL,
            base_url=cfg.OPENAI_COMPATIBLE_BASE_URL,
            api_key=cfg.OPENAI_COMPATIBLE_API_KEY,
            temperature=temperature,
        )
    ]


def _build_ollama_model(cfg: Settings, temperature: float) -> list[Any]:
    """Return a ChatOpenAI pointed at Ollama's /v1 OpenAI-compat endpoint."""
    from langchain_openai import ChatOpenAI

    base_url = cfg.OLLAMA_BASE_URL.rstrip("/") + "/v1"
    logger.info("ollama_provider_selected", base_url=base_url, model=cfg.OLLAMA_MODEL)
    return [
        ChatOpenAI(
            model=cfg.OLLAMA_MODEL,
            base_url=base_url,
            api_key="ollama",          # Ollama ignores the key; must be non-empty
            temperature=temperature,
        )
    ]


def _build_gemini_model(cfg: Settings, temperature: float) -> list[Any]:
    """Return a ChatGoogleGenerativeAI instance when GOOGLE_API_KEY is set."""
    if not cfg.GOOGLE_API_KEY:
        logger.warning("gemini_provider_skipped", reason="GOOGLE_API_KEY not set")
        return []
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI

        return [
            ChatGoogleGenerativeAI(
                model=cfg.GEMINI_MODEL,
                google_api_key=cfg.GOOGLE_API_KEY,
                temperature=temperature,
            )
        ]
    except ImportError:
        logger.warning(
            "gemini_provider_skipped",
            reason="langchain-google-genai not installed (pip install langchain-google-genai)",
        )
        return []


# ── Grace-degradation cross-provider fallbacks ───────────────────────────────


def _cross_provider_fallbacks(cfg: Settings, temperature: float) -> list[Any]:
    """
    After the primary chain fails, try OpenAI gpt-4o-mini then Anthropic claude-haiku.
    These are always appended if credentials are available, regardless of LLM_PROVIDER.
    """
    fallbacks: list[Any] = []
    if cfg.OPENAI_API_KEY:
        from langchain_openai import ChatOpenAI

        fallbacks.append(
            ChatOpenAI(model=cfg.FALLBACK_MODEL, api_key=cfg.OPENAI_API_KEY, temperature=temperature)
        )
    if cfg.ANTHROPIC_API_KEY:
        from langchain_anthropic import ChatAnthropic

        fallbacks.append(
            ChatAnthropic(model=cfg.TERTIARY_MODEL, api_key=cfg.ANTHROPIC_API_KEY, temperature=temperature)
        )
    return fallbacks


# ── Public API ────────────────────────────────────────────────────────────────


def fallback_llm_chain(
    settings: Settings | None = None,
    temperature: float = 0.2,
) -> list[Any]:
    """Build ordered LLM list: primary provider chain → cross-provider safety fallbacks.

    Chain order depends on LLM_PROVIDER setting:
      openai            → gpt-4o → gpt-4o-mini → (anthropic if set)
      openai_compatible → <compat model> → gpt-4o-mini → (anthropic if set)
      ollama            → <ollama model> → gpt-4o-mini → (anthropic if set)
      gemini            → <gemini model> → gpt-4o-mini → (anthropic if set)
    """
    cfg = settings or get_settings()
    provider = (cfg.LLM_PROVIDER or "openai").lower().strip()

    # Build primary chain
    primary: list[Any]
    if provider == "openai":
        primary = _build_openai_models(cfg, temperature)
    elif provider == "openai_compatible":
        primary = _build_openai_compatible_model(cfg, temperature)
    elif provider == "ollama":
        primary = _build_ollama_model(cfg, temperature)
    elif provider == "gemini":
        primary = _build_gemini_model(cfg, temperature)
    else:
        logger.warning("unknown_llm_provider", provider=provider, fallback="openai")
        primary = _build_openai_models(cfg, temperature)

    # Append cross-provider safety net (dedup by identity)
    seen_models: set[str] = set()
    chain: list[Any] = []
    for m in primary:
        label = getattr(m, "model_name", getattr(m, "model", str(m)))
        if label not in seen_models:
            seen_models.add(label)
            chain.append(m)

    for m in _cross_provider_fallbacks(cfg, temperature):
        label = getattr(m, "model_name", getattr(m, "model", str(m)))
        if label not in seen_models:
            seen_models.add(label)
            chain.append(m)

    logger.info(
        "llm_fallback_chain_built",
        provider=provider,
        chain_length=len(chain),
        models=[getattr(m, "model_name", getattr(m, "model", str(m))) for m in chain],
    )
    return chain


def invoke_with_fallback(
    messages: Any,
    settings: Settings | None = None,
    config: dict | None = None,
    temperature: float = 0.2,
) -> Any:
    """Invoke LLMs in fallback order until one succeeds."""
    models = fallback_llm_chain(settings=settings, temperature=temperature)
    if not models:
        raise RuntimeError(
            "No LLM providers configured. "
            "Set LLM_PROVIDER and the corresponding credentials in .env."
        )

    last_error: Exception | None = None
    for idx, model in enumerate(models):
        model_label = getattr(model, "model_name", getattr(model, "model", str(model)))
        try:
            return model.invoke(messages, config=config)
        except Exception as exc:  # noqa: BLE001 — intentional catch-all for LLM fallback chain
            last_error = exc
            logger.warning(
                "llm_fallback_triggered",
                model=model_label,
                attempt_index=idx,
                error=str(exc),
            )

    raise RuntimeError(f"All fallback LLM models failed: {last_error}") from last_error
