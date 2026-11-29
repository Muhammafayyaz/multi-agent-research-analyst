"""Unit tests for Langfuse observability client and graceful degradation."""

from unittest.mock import MagicMock, patch

from src.config import Settings
from src.observability.langfuse_client import (
    build_run_config,
    get_callback_handler,
    init_langfuse,
)


def test_langfuse_init_without_keys_returns_none():
    cfg = Settings(LANGFUSE_PUBLIC_KEY=None, LANGFUSE_SECRET_KEY=None)
    assert init_langfuse(settings=cfg) is None
    assert get_callback_handler(settings=cfg) is None


def test_callback_handler_created_with_keys():
    cfg = Settings(
        LANGFUSE_PUBLIC_KEY="pk-lf-test-1234",
        LANGFUSE_SECRET_KEY="sk-lf-test-5678",
        LANGFUSE_HOST="https://cloud.langfuse.com",
    )
    mock_handler = MagicMock()
    with patch(
        "langfuse.langchain.CallbackHandler", return_value=mock_handler
    ) as mock_cls:
        handler = get_callback_handler(settings=cfg)

    assert handler is mock_handler
    mock_cls.assert_called_once_with(public_key="pk-lf-test-1234")

    with patch(
        "src.observability.langfuse_client.get_callback_handler",
        return_value=mock_handler,
    ):
        run_cfg = build_run_config(
            job_id="job-abc-123", topic="Quantum Computing", settings=cfg
        )

    assert run_cfg["callbacks"] == [mock_handler]
    assert run_cfg["configurable"] == {"thread_id": "job-abc-123"}
    assert run_cfg["metadata"]["trace_id"] == "job-abc-123"
    assert run_cfg["metadata"]["session_id"] == "job-abc-123"
    assert run_cfg["metadata"]["tags"] == ["research", "quantum"]
