"""Researcher node: gathers web sources via Firecrawl and synthesizes findings."""

import json
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from src.config import get_settings
from src.resilience.budget import BudgetTracker
from src.resilience.retry import invoke_with_fallback
from src.state import ResearchState
from src.tools.firecrawl_tool import chunk_if_needed, estimate_tokens, search_and_scrape
from src.tools.prompts import load_prompt
from src.utils.logger import get_logger

logger = get_logger(__name__)

try:
    from langfuse import observe
except ImportError:

    def observe(*args: Any, **kwargs: Any):  # type: ignore[misc]
        """No-op fallback when langfuse is unavailable."""

        def decorator(fn: Any) -> Any:
            return fn

        return decorator


def _extract_token_counts(
    response: Any, prompt_text: str, output_text: str
) -> tuple[int, int]:
    """Extract prompt/completion token counts from LLM response metadata or estimate them."""
    meta = getattr(response, "response_metadata", None) or {}
    usage = meta.get("token_usage") or meta.get("usage") or {}
    prompt_tokens = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    completion_tokens = int(
        usage.get("completion_tokens") or usage.get("output_tokens") or 0
    )
    if prompt_tokens == 0 and completion_tokens == 0:
        prompt_tokens = estimate_tokens(prompt_text)
        completion_tokens = estimate_tokens(output_text)
    return prompt_tokens, completion_tokens


def _parse_json_response(content: str) -> dict[str, Any]:
    """Parse JSON from an LLM response, stripping markdown code fences if present."""
    cleaned = content.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    return {"analysis": content, "citations": []}


@observe(name="researcher_node")
def researcher_node(state: ResearchState, config: dict | None = None) -> dict[str, Any]:
    """Search and scrape sources for sub-questions, then synthesize with LLM."""
    settings = get_settings()
    sub_questions = state.get("sub_questions") or [state.get("topic", "")]
    critic_feedback = state.get("critic_feedback", "")

    seen_urls: set[str] = {
        r.get("url", "") for r in state.get("search_results", []) if r.get("url")
    }
    new_results: list[dict[str, Any]] = []

    for question in sub_questions:
        hits = search_and_scrape(question, limit=3, settings=settings)
        for hit in hits:
            url = hit.get("url", "")
            if url and url in seen_urls:
                continue
            if url:
                seen_urls.add(url)
            chunks = chunk_if_needed(hit.get("markdown", ""), max_tokens=4000)
            trimmed_hit = {
                **hit,
                "markdown": chunks[0] if chunks else "",
                "chunk_count": len(chunks),
            }
            new_results.append(trimmed_hit)

    all_sources = list(state.get("search_results", [])) + new_results
    sources_context = "\n\n".join(
        f"### Source: {s.get('title', 'Untitled')}\nURL: {s.get('url', '')}\n{s.get('markdown', '')[:3000]}"
        for s in all_sources[:10]
    )

    system_prompt = load_prompt("researcher")
    human_prompt = (
        f"Topic: {state.get('topic', '')}\n"
        f"Sub-questions: {json.dumps(sub_questions)}\n"
        f"Prior Critic Feedback: {critic_feedback or 'None'}\n\n"
        f"Collected Sources:\n{sources_context or 'No web sources retrieved.'}"
    )

    prev_usage = state.get("token_usage") or {"prompt": 0, "completion": 0, "total": 0}
    tracker = BudgetTracker(
        max_tokens=settings.MAX_TOKENS_PER_RUN, used_tokens=prev_usage.get("total", 0)
    )
    tracker.check()
    estimated_call_tokens = estimate_tokens(system_prompt + human_prompt)
    if tracker.used_tokens + estimated_call_tokens > tracker.max_tokens:
        tracker.record_usage(estimated_call_tokens)

    response = invoke_with_fallback(
        [SystemMessage(content=system_prompt), HumanMessage(content=human_prompt)],
        settings=settings,
        config=config,
    )
    raw_content = getattr(response, "content", str(response))
    prompt_toks, completion_toks = _extract_token_counts(
        response, system_prompt + human_prompt, raw_content
    )
    tracker.record_usage(prompt_toks + completion_toks)

    parsed = _parse_json_response(raw_content)
    updated_usage = {
        "prompt": prev_usage.get("prompt", 0) + prompt_toks,
        "completion": prev_usage.get("completion", 0) + completion_toks,
        "total": tracker.used_tokens,
    }

    logger.info(
        "researcher_completed",
        new_sources=len(new_results),
        total_tokens=updated_usage["total"],
    )

    return {
        "analysis": parsed.get("analysis", raw_content),
        "search_results": new_results,
        "citations": parsed.get("citations", []),
        "token_usage": updated_usage,
        "current_step": "researched",
    }
