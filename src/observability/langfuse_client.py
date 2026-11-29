"""Langfuse observability client, callback handler, and trace config builder."""

import os
from typing import Any

from src.config import Settings, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


def init_langfuse(settings: Settings | None = None) -> Any:
    """Initialize and return a Langfuse client, or None if keys are missing."""
    cfg = settings or get_settings()
    if not cfg.LANGFUSE_PUBLIC_KEY or not cfg.LANGFUSE_SECRET_KEY:
        logger.warning(
            "langfuse_disabled",
            reason="LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY is not set",
        )
        return None

    os.environ.setdefault("LANGFUSE_PUBLIC_KEY", cfg.LANGFUSE_PUBLIC_KEY)
    os.environ.setdefault("LANGFUSE_SECRET_KEY", cfg.LANGFUSE_SECRET_KEY)
    os.environ.setdefault("LANGFUSE_HOST", cfg.LANGFUSE_HOST)

    from langfuse import Langfuse

    client = Langfuse(
        public_key=cfg.LANGFUSE_PUBLIC_KEY,
        secret_key=cfg.LANGFUSE_SECRET_KEY,
        host=cfg.LANGFUSE_HOST,
    )
    logger.info("langfuse_initialized", host=cfg.LANGFUSE_HOST)
    return client


def get_callback_handler(
    settings: Settings | None = None,
) -> Any:
    """Return a Langfuse LangChain CallbackHandler, or None if keys are missing."""
    cfg = settings or get_settings()
    if not cfg.LANGFUSE_PUBLIC_KEY or not cfg.LANGFUSE_SECRET_KEY:
        logger.warning(
            "langfuse_callback_skipped",
            reason="LANGFUSE_PUBLIC_KEY or LANGFUSE_SECRET_KEY is not set",
        )
        return None

    os.environ.setdefault("LANGFUSE_PUBLIC_KEY", cfg.LANGFUSE_PUBLIC_KEY)
    os.environ.setdefault("LANGFUSE_SECRET_KEY", cfg.LANGFUSE_SECRET_KEY)
    os.environ.setdefault("LANGFUSE_HOST", cfg.LANGFUSE_HOST)

    from langfuse.langchain import CallbackHandler

    return CallbackHandler(public_key=cfg.LANGFUSE_PUBLIC_KEY)


def build_run_config(
    job_id: str,
    topic: str = "",
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Build LangGraph invocation config with checkpointer thread_id and Langfuse callbacks."""
    handler = get_callback_handler(settings=settings)
    topic_keyword = topic.strip().split()[0].lower() if topic.strip() else "general"
    tags = ["research", topic_keyword]

    return {
        "callbacks": [handler] if handler else [],
        "configurable": {"thread_id": job_id},
        "metadata": {
            "trace_id": job_id,
            "session_id": job_id,
            "tags": tags,
            "langfuse_session_id": job_id,
            "langfuse_tags": tags,
        },
    }


def flush_langfuse(client: Any | None = None) -> None:
    """Flush pending Langfuse events cleanly on shutdown."""
    if client is not None and hasattr(client, "flush"):
        client.flush()
