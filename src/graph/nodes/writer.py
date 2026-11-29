"""Writer node: produces the final structured Markdown research report."""

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from src.config import get_settings
from src.graph.nodes._utils import (
    extract_token_counts,
    finalize_token_usage,
    observe,
    prepare_budget_tracker,
)
from src.resilience.retry import invoke_with_fallback
from src.state import ResearchState
from src.tools.prompts import load_prompt
from src.utils.logger import get_logger

logger = get_logger(__name__)


@observe(name="writer_node")
def writer_node(state: ResearchState, config: dict | None = None) -> dict[str, Any]:
    """Generate the final structured Markdown report with citations and confidence score."""
    settings = get_settings()
    topic = state.get("topic", "Research")
    analysis = state.get("analysis", "")
    citations = state.get("citations", [])
    critic_feedback = state.get("critic_feedback", "")
    score = int((state.get("confidence_scores") or {}).get("score", 0))

    system_prompt = load_prompt("writer")
    human_prompt = (
        f"Topic: {topic}\n"
        f"Confidence Score: {score}/100\n"
        f"Critic Feedback: {critic_feedback}\n\n"
        f"Synthesized Analysis:\n{analysis}\n\n"
        f"Citations:\n{json.dumps(citations, indent=2)}"
    )

    prev_usage = state.get("token_usage")
    tracker = prepare_budget_tracker(
        prev_usage, settings.MAX_TOKENS_PER_RUN, system_prompt + human_prompt
    )

    response = invoke_with_fallback(
        [SystemMessage(content=system_prompt), HumanMessage(content=human_prompt)],
        settings=settings,
        config=config,
    )
    report = getattr(response, "content", str(response)).strip()
    prompt_toks, completion_toks = extract_token_counts(
        response, system_prompt + human_prompt, report
    )
    updated_usage = finalize_token_usage(
        prev_usage, tracker, prompt_toks, completion_toks
    )

    logger.info("writer_completed", report_length=len(report), confidence_score=score)
    return {
        "final_report": report,
        "token_usage": updated_usage,
        "current_step": "completed",
    }
