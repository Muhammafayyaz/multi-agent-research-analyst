"""Unit tests for planner, critic, and writer graph nodes (mocked LLM)."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.graph.nodes.critic import critic_node
from src.graph.nodes.planner import planner_node
from src.graph.nodes.writer import writer_node
from src.state import ResearchState


def _base_state(**overrides) -> ResearchState:
    state: ResearchState = {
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
    state.update(overrides)
    return state


def test_planner_returns_at_least_3_sub_questions():
    mock_resp = SimpleNamespace(
        content=json.dumps(
            {
                "sub_questions": [
                    "How is AI used in medical imaging diagnostics?",
                    "What are the FDA regulatory frameworks for clinical AI?",
                    "What privacy risks arise from EHR training datasets?",
                ]
            }
        ),
        response_metadata={
            "token_usage": {"prompt_tokens": 50, "completion_tokens": 40}
        },
    )
    with patch("src.graph.nodes.planner.invoke_with_fallback", return_value=mock_resp):
        result = planner_node(_base_state())

    assert len(result["sub_questions"]) >= 3
    assert result["current_step"] == "planned"
    assert result["token_usage"]["total"] == 90


def test_planner_rejects_fewer_than_3_sub_questions():
    mock_resp = SimpleNamespace(
        content=json.dumps({"sub_questions": ["Only one question?"]}),
        response_metadata={
            "token_usage": {"prompt_tokens": 20, "completion_tokens": 10}
        },
    )
    with (
        patch("src.graph.nodes.planner.invoke_with_fallback", return_value=mock_resp),
        pytest.raises(ValueError, match="at least 3"),
    ):
        planner_node(_base_state())


def test_critic_detects_unsupported_claims():
    mock_resp = SimpleNamespace(
        content=json.dumps(
            {
                "needs_revision": True,
                "confidence_score": 45,
                "critic_feedback": "Claim about 99% diagnostic accuracy is not in search_results.",
                "unsupported_claims": [
                    "AI achieves 99% diagnostic accuracy across all cancers."
                ],
            }
        ),
        response_metadata={
            "token_usage": {"prompt_tokens": 80, "completion_tokens": 50}
        },
    )
    state = _base_state(
        analysis="AI achieves 99% diagnostic accuracy across all cancers.",
        search_results=[
            {
                "url": "https://example.com/fda-ai",
                "title": "FDA AI Devices",
                "markdown": "FDA has cleared over 900 AI-enabled medical devices.",
            }
        ],
    )
    with patch("src.graph.nodes.critic.invoke_with_fallback", return_value=mock_resp):
        result = critic_node(state)

    assert result["confidence_scores"]["needs_revision"] is True
    assert result["confidence_scores"]["score"] == 45
    assert len(result["confidence_scores"]["unsupported_claims"]) == 1
    assert result["current_step"] == "critiqued"


def test_writer_includes_citations_in_report():
    expected_report = (
        "# Research Report: AI in Healthcare\n\n"
        "## Introduction\nAI is transforming clinical workflows.\n\n"
        "## Key Findings\nFDA cleared 900+ devices.\n\n"
        "## Analysis\nRadiology leads adoption.\n\n"
        "## Contradictions\nNone identified.\n\n"
        "## Conclusion\nStrong momentum with governance needs.\n\n"
        "## References\n- [FDA AI Devices](https://example.com/fda-ai)\n\n"
        "Confidence Score: 88/100"
    )
    mock_resp = SimpleNamespace(
        content=expected_report,
        response_metadata={
            "token_usage": {"prompt_tokens": 100, "completion_tokens": 120}
        },
    )
    state = _base_state(
        analysis="FDA cleared 900+ AI devices.",
        citations=[{"url": "https://example.com/fda-ai", "title": "FDA AI Devices"}],
        confidence_scores={
            "score": 88,
            "needs_revision": False,
            "unsupported_claims": [],
        },
    )
    with patch("src.graph.nodes.writer.invoke_with_fallback", return_value=mock_resp):
        result = writer_node(state)

    assert "https://example.com/fda-ai" in result["final_report"]
    assert "Confidence Score: 88/100" in result["final_report"]
    assert result["current_step"] == "completed"
