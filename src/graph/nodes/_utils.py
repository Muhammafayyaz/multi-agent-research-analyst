"""Shared helpers for graph nodes (JSON parsing, token tracking, Langfuse @observe)."""

import json
from typing import Any

from src.resilience.budget import BudgetTracker
from src.tools.firecrawl_tool import estimate_tokens

try:
    from langfuse import observe
except ImportError:

    def observe(*args: Any, **kwargs: Any):  # type: ignore[misc]
        """No-op fallback when langfuse is unavailable."""

        def decorator(fn: Any) -> Any:
            return fn

        return decorator


def extract_token_counts(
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


def parse_json_response(
    content: str, fallback: dict[str, Any] | None = None
) -> dict[str, Any]:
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
    return fallback if fallback is not None else {}


def prepare_budget_tracker(
    prev_usage: dict[str, Any] | None, max_tokens: int, prompt_text: str
) -> BudgetTracker:
    """Create a BudgetTracker from prior state usage and verify pre-call headroom."""
    usage = prev_usage or {"prompt": 0, "completion": 0, "total": 0}
    tracker = BudgetTracker(
        max_tokens=max_tokens, used_tokens=int(usage.get("total", 0))
    )
    tracker.check()
    estimated_prompt = estimate_tokens(prompt_text)
    if tracker.used_tokens + estimated_prompt > tracker.max_tokens:
        tracker.record_usage(estimated_prompt)
    return tracker


def finalize_token_usage(
    prev_usage: dict[str, Any] | None,
    tracker: BudgetTracker,
    prompt_tokens: int,
    completion_tokens: int,
) -> dict[str, int]:
    """Record actual LLM token usage and return updated state token_usage dict."""
    usage = prev_usage or {"prompt": 0, "completion": 0, "total": 0}
    tracker.record_usage(prompt_tokens + completion_tokens)
    return {
        "prompt": int(usage.get("prompt", 0)) + prompt_tokens,
        "completion": int(usage.get("completion", 0)) + completion_tokens,
        "total": tracker.used_tokens,
    }
