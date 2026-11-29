"""Unit tests for retry policy, token budget enforcement, and LLM fallback chain."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from src.config import Settings
from src.resilience.budget import BudgetExceeded, BudgetTracker
from src.resilience.retry import invoke_with_fallback, retry_policy


def test_retry_policy_retries_and_succeeds():
    attempts = {"count": 0}

    @retry_policy(max_attempts=3)
    def flaky_call() -> str:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise RuntimeError("transient 503")
        return "ok"

    with patch("tenacity.nap.time.sleep", return_value=None):
        result = flaky_call()

    assert result == "ok"
    assert attempts["count"] == 3


def test_budget_tracker_raises_when_exceeded():
    tracker = BudgetTracker(max_tokens=1000)
    tracker.record_usage(600)
    assert tracker.remaining == 400

    with pytest.raises(BudgetExceeded, match="Token budget exceeded"):
        tracker.record_usage(500)


def test_fallback_llm_chain_falls_back_to_secondary():
    primary = MagicMock()
    primary.model_name = "gpt-4o"
    primary.invoke.side_effect = RuntimeError("429 RateLimitError on primary")

    secondary = MagicMock()
    secondary.model_name = "gpt-4o-mini"
    secondary.invoke.return_value = SimpleNamespace(content="fallback response")

    cfg = Settings(OPENAI_API_KEY="sk-test")
    with patch(
        "src.resilience.retry.fallback_llm_chain", return_value=[primary, secondary]
    ):
        resp = invoke_with_fallback([{"role": "user", "content": "hi"}], settings=cfg)

    assert resp.content == "fallback response"
    assert primary.invoke.call_count == 1
    assert secondary.invoke.call_count == 1
