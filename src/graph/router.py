"""Conditional routing logic after the critic node."""

from typing import Literal

from src.state import ResearchState


def route_after_critic(state: ResearchState) -> Literal["iterate", "writer"]:
    """Route to 'iterate' if revision is needed and budget remains, else 'writer'."""
    confidence = state.get("confidence_scores") or {}
    needs_revision = bool(confidence.get("needs_revision", False))
    iteration_count = state.get("iteration_count", 0)
    max_iterations = state.get("max_iterations", 2)

    if needs_revision and iteration_count < max_iterations:
        return "iterate"
    return "writer"
