"""Retry policies and LLM model fallback chains."""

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


def fallback_llm_chain(
    settings: Settings | None = None,
    temperature: float = 0.2,
) -> list[Any]:
    """Build ordered LLM fallback list: primary -> secondary -> tertiary (if configured)."""
    cfg = settings or get_settings()
    chain: list[Any] = []

    if cfg.OPENAI_API_KEY:
        from langchain_openai import ChatOpenAI

        chain.append(
            ChatOpenAI(
                model=cfg.MODEL_NAME,
                api_key=cfg.OPENAI_API_KEY,
                temperature=temperature,
            )
        )
        chain.append(
            ChatOpenAI(
                model=cfg.FALLBACK_MODEL,
                api_key=cfg.OPENAI_API_KEY,
                temperature=temperature,
            )
        )

    if cfg.ANTHROPIC_API_KEY:
        from langchain_anthropic import ChatAnthropic

        chain.append(
            ChatAnthropic(
                model=cfg.TERTIARY_MODEL,
                api_key=cfg.ANTHROPIC_API_KEY,
                temperature=temperature,
            )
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
            "No LLM providers configured. Set OPENAI_API_KEY (or ANTHROPIC_API_KEY)."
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
