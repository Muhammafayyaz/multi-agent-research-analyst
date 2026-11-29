"""Critic node: cross-references analysis against actual search_results."""

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from src.config import get_settings
from src.graph.nodes._utils import (
    extract_token_counts,
    finalize_token_usage,
    observe,
    parse_json_response,
    prepare_budget_tracker,
)
from src.resilience.retry import invoke_with_fallback
from src.state import ResearchState
from src.tools.prompts import load_prompt
from src.utils.logger import get_logger

logger = get_logger(__name__)


@observe(name="critic_node")
def critic_node(state: ResearchState, config: dict | None = None) -> dict[str, Any]:
    """Cross-reference analysis against scraped search_results and score confidence."""
    settings = get_settings()
    analysis = state.get("analysis", "")
    search_results = state.get("search_results", [])

    sources_summary = "\n\n".join(
        f"URL: {s.get('url', '')}\nTitle: {s.get('title', '')}\nExcerpt: {s.get('markdown', '')[:2000]}"
        for s in search_results[:10]
    )

    system_prompt = load_prompt("critic")
    human_prompt = (
        f"Topic: {state.get('topic', '')}\n\n"
        f"Researcher Analysis:\n{analysis}\n\n"
        f"Actual Search Results (Ground Truth):\n{sources_summary or 'No search results available.'}"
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
    raw_content = getattr(response, "content", str(response))
    prompt_toks, completion_toks = extract_token_counts(
        response, system_prompt + human_prompt, raw_content
    )
    updated_usage = finalize_token_usage(
        prev_usage, tracker, prompt_toks, completion_toks
    )

    parsed = parse_json_response(raw_content)
    raw_score = parsed.get("confidence_score", 50)
    try:
        score = int(raw_score)
    except (TypeError, ValueError):
        score = 50
    score = max(0, min(100, score))

    unsupported = parsed.get("unsupported_claims", [])
    if not isinstance(unsupported, list):
        unsupported = [str(unsupported)]

    needs_revision = bool(parsed.get("needs_revision", False))
    feedback = str(parsed.get("critic_feedback", "")).strip()
    if not feedback:
        feedback = json.dumps(parsed) if parsed else raw_content

    logger.info(
        "critic_completed",
        confidence_score=score,
        needs_revision=needs_revision,
        unsupported_count=len(unsupported),
    )

    return {
        "critic_feedback": feedback,
        "confidence_scores": {
            "score": score,
            "needs_revision": needs_revision,
            "unsupported_claims": unsupported,
        },
        "token_usage": updated_usage,
        "current_step": "critiqued",
    }
