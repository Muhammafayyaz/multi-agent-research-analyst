"""Shared typed state for the Multi-Agent Research Analyst LangGraph workflow."""

import operator
from typing import Annotated, TypedDict


class ResearchState(TypedDict):
    """Shared state passed across all graph nodes with append reducers for list fields."""

    topic: str
    sub_questions: list[str]
    search_results: Annotated[list[dict], operator.add]
    analysis: str
    critic_feedback: str
    confidence_scores: dict
    final_report: str
    citations: Annotated[list[dict], operator.add]
    current_step: str
    iteration_count: int
    max_iterations: int
    token_usage: dict
