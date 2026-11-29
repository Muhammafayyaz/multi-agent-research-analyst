"""Unit tests for quota-aware Firecrawl tools."""

from unittest.mock import MagicMock

from src.config import Settings
from src.tools.firecrawl_tool import (
    chunk_if_needed,
    estimate_tokens,
    search_and_scrape,
)


def test_search_deduplicates_urls():
    mock_client = MagicMock()
    mock_client.search.return_value = {
        "data": [
            {"url": "https://example.com/a/", "title": "A1"},
            {"url": "https://example.com/a#section", "title": "A2"},
            {"url": "https://example.com/b", "title": "B"},
        ]
    }
    mock_client.scrape.side_effect = [
        {"data": {"markdown": "Content A", "metadata": {"title": "A"}}},
        {"data": {"markdown": "Content B", "metadata": {"title": "B"}}},
    ]

    cfg = Settings(FIRECRAWL_API_KEY="fc-test-key")
    results = search_and_scrape(
        "quantum computing", limit=5, client=mock_client, settings=cfg
    )

    assert len(results) == 2
    assert mock_client.scrape.call_count == 2
    assert results[0]["url"] == "https://example.com/a/"
    assert results[1]["url"] == "https://example.com/b"


def test_search_handles_429_gracefully():
    mock_client = MagicMock()
    mock_client.search.return_value = {
        "data": [
            {"url": "https://example.com/1", "title": "One"},
            {"url": "https://example.com/2", "title": "Two"},
        ]
    }
    # First URL hits 429 on all 3 retry attempts -> partial failure logged, second URL succeeds
    mock_client.scrape.side_effect = [
        Exception("429 Too Many Requests"),
        Exception("429 Too Many Requests"),
        Exception("429 Too Many Requests"),
        {"data": {"markdown": "Recovered content", "metadata": {"title": "Two"}}},
    ]

    cfg = Settings(FIRECRAWL_API_KEY="fc-test-key")
    results = search_and_scrape(
        "quantum computing", limit=5, client=mock_client, settings=cfg
    )

    assert len(results) == 1
    assert results[0]["url"] == "https://example.com/2"
    assert results[0]["markdown"] == "Recovered content"


def test_estimate_tokens_returns_positive():
    assert estimate_tokens("Quantum computing uses qubits.") > 0
    assert estimate_tokens("") == 0


def test_chunk_if_needed_splits_long_text():
    long_text = ("word " * 4000).strip()  # ~20,000 chars (~5,000 tokens)
    chunks = chunk_if_needed(long_text, max_tokens=1000)

    assert len(chunks) > 1
    assert all(len(c) <= 4000 for c in chunks)
