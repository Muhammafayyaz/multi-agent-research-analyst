"""Structured logging with job_id correlation IDs via structlog."""

import logging
from typing import Any

import structlog
from structlog.contextvars import (
    bind_contextvars,
    clear_contextvars,
    unbind_contextvars,
)


def configure_logging(log_level: str = "INFO") -> None:
    """Configure structlog and standard logging for JSON structured output."""
    level = getattr(logging, log_level.upper(), logging.INFO)
    logging.basicConfig(format="%(message)s", level=level)

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.stdlib.add_log_level,
            structlog.stdlib.add_logger_name,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> Any:
    """Return a bound structlog logger."""
    return structlog.get_logger(name)


def bind_job_id(job_id: str) -> None:
    """Bind job_id to structlog contextvars for the current execution context."""
    bind_contextvars(job_id=job_id)


def unbind_job_id() -> None:
    """Remove job_id from structlog contextvars."""
    unbind_contextvars("job_id")


def clear_log_context() -> None:
    """Clear all structlog contextvars."""
    clear_contextvars()
