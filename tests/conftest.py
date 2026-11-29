"""Shared pytest fixtures for unit and integration tests."""

import pytest

from src.config import Settings
from src.state import ResearchState


@pytest.fixture
def test_settings() -> Settings:
    """Return isolated test Settings without requiring external API keys."""
    return Settings(
        OPENAI_API_KEY="sk-test-openai",
        FIRECRAWL_API_KEY="fc-test-firecrawl",
        LANGFUSE_PUBLIC_KEY=None,
        LANGFUSE_SECRET_KEY=None,
        DATABASE_URL="sqlite:///:memory:",
        MAX_ITERATIONS=2,
        MAX_TOKENS_PER_RUN=50000,
    )


@pytest.fixture
def sample_state() -> ResearchState:
    """Return a clean initial ResearchState dictionary."""
    return {
        "topic": "AI in Healthcare",
        "sub_questions": [],
        "search_results": [],
        "analysis": "",
        "critic_feedback": "",
        "confidence_scores": {},
        "final_report": "",
        "citations": [],
        "current_step": "init",
        "iteration_count": 0,
        "max_iterations": 2,
        "token_usage": {"prompt": 0, "completion": 0, "total": 0},
    }
