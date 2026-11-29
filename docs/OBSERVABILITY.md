# Observability & Tracing Guide

The Multi-Agent Research Analyst uses **Langfuse** for distributed LLM tracing and **structlog** for structured JSON logging with `job_id` correlation IDs.

## 1. How Traces Are Structured

Every research run creates **one Langfuse trace** (`trace_id = job_id`, `session_id = job_id`, `tags = ["research", <topic_keyword>]`) via `build_run_config()` in [langfuse_client.py](../src/observability/langfuse_client.py).

Inside each trace, LangGraph and `@observe` emit nested spans:
1. `planner_node` → LLM generation (`gpt-4o` / fallback)
2. `researcher_node` → Firecrawl `/search` + `/scrape` calls → LLM generation
3. `critic_node` → ground-truth verification LLM generation
4. `iterate` (if `needs_revision` and `iteration_count < max_iterations`) → loop back to `researcher_node`
5. `writer_node` → final report LLM generation

## 2. Viewing Traces in Langfuse

1. Open your Langfuse dashboard (default: `https://cloud.langfuse.com` or your `LANGFUSE_HOST`).
2. Navigate to **Tracing → Traces**.
3. Filter by `session_id` (`job_id`) or tag (`research`).
4. Click a trace to inspect the waterfall timeline.

### Trace Waterfall Screenshot Placeholder
```text
[Screenshot Placeholder: Langfuse Trace Waterfall showing planner -> researcher -> critic -> writer spans]
```

## 3. What to Look For

- **Tool Failures & Rate Limits:** Inspect `researcher_node` spans and `structlog` events (`firecrawl_rate_limited`, `firecrawl_scrape_partial_failure`) to spot HTTP 429s or failing URLs.
- **LLM Latency:** Compare per-node duration in the waterfall; high latency on `researcher_node` usually indicates oversized scraped markdown or fallback model retries (`llm_fallback_triggered`).
- **Token Cost & Budgets:** Check prompt/completion token counts per generation against `MAX_TOKENS_PER_RUN` (default `50,000`).

### Token Cost Breakdown Screenshot Placeholder
```text
[Screenshot Placeholder: Langfuse Generation Cost & Token Usage Breakdown]
```

## 4. Graceful Degradation

If `LANGFUSE_PUBLIC_KEY` or `LANGFUSE_SECRET_KEY` is missing:
- `init_langfuse()` and `get_callback_handler()` log a warning and return `None`.
- `structlog` continues emitting correlation-tagged JSON logs (`job_id`) to stdout.
