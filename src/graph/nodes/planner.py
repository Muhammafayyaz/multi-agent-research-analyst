"""Planner node: decomposes research topic into 3-5 specific sub-questions."""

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


@observe(name="planner_node")
def planner_node(state: ResearchState, config: dict | None = None) -> dict[str, Any]:
    """Decompose the topic into at least 3 specific sub-questions."""
    settings = get_settings()
    topic = state.get("topic", "").strip()

    system_prompt = load_prompt("planner")
    human_prompt = f"Research Topic: {topic}"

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
    sub_questions = [
        str(q).strip() for q in parsed.get("sub_questions", []) if str(q).strip()
    ]
    if len(sub_questions) < 3:
        raise ValueError(
            f"Planner must return at least 3 sub_questions, got {len(sub_questions)}"
        )

    logger.info("planner_completed", sub_question_count=len(sub_questions))
    return {
        "sub_questions": sub_questions[:5],
        "token_usage": updated_usage,
        "current_step": "planned",
    }
