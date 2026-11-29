# Architecture Deep Dive

## State Graph

```mermaid
flowchart TD
    START([▶ START]) --> planner["🗂️ planner_node\nLLM: topic → sub_questions\nRetryPolicy: 3× exp backoff"]
    planner --> researcher["🔍 researcher_node\nFirecrawl search + scrape\nBudgetTracker guard\nLLM: synthesis + citations\nRetryPolicy: 3× exp backoff"]
    researcher --> critic["🧐 critic_node\nLLM: cross-reference analysis\nvs. actual search_results\nRetryPolicy: 3× exp backoff"]
    critic --> router{route_after_critic\nneeds_revision AND\niteration_count < max_iterations?}
    router -- Yes --> iterate["🔄 iterate_node\niteration_count += 1\n(no RetryPolicy needed)"]
    iterate --> researcher
    router -- No --> writer["✍️ writer_node\nLLM: structured Markdown report\nRetryPolicy: 3× exp backoff"]
    writer --> END([⏹ END])
```

## Data Flow

```mermaid
sequenceDiagram
    participant Client
    participant FastAPI
    participant Graph
    participant Firecrawl
    participant OpenAI
    participant Langfuse
    participant SQLite/PG as Checkpointer

    Client->>FastAPI: POST /research {topic}
    FastAPI-->>Client: 202 {job_id, stream_url}
    FastAPI->>Graph: asyncio.create_task → invoke_research(job_id)
    Graph->>Checkpointer: save checkpoint (thread_id=job_id)
    Graph->>OpenAI: planner LLM call
    OpenAI-->>Graph: sub_questions JSON
    loop For each sub_question
        Graph->>Firecrawl: search_and_scrape(question)
        Firecrawl-->>Graph: [{url, title, markdown}]
    end
    Graph->>OpenAI: researcher LLM synthesis
    OpenAI-->>Graph: {analysis, citations}
    Graph->>OpenAI: critic LLM cross-reference
    OpenAI-->>Graph: {needs_revision, confidence_score}
    Graph->>OpenAI: writer LLM final report
    OpenAI-->>Graph: Markdown report
    Graph->>Langfuse: flush trace (nested spans)
    Graph-->>FastAPI: final_state
    Client->>FastAPI: GET /research/{job_id}/stream  [SSE]
    FastAPI-->>Client: event: node_completed × N
    FastAPI-->>Client: event: job_completed
```

## Why the Checkpointer Matters

LangGraph's `checkpointer` serialises the entire `ResearchState` after every node transition using the `thread_id` as a key. This means:

1. **Crash recovery** — Kill the API process mid-run. On restart, call `graph.invoke(state, config={"configurable": {"thread_id": job_id}})` with the same `job_id`. LangGraph replays from the last saved checkpoint rather than starting over.
2. **Debuggability** — Every intermediate state is queryable. You can inspect exactly what the Researcher returned before the Critic rejected it.
3. **Dev vs Prod** — `SqliteSaver` (`:memory:` or file) for local dev; `PostgresSaver` for multi-worker production. Switching requires only changing `DATABASE_URL`.

## Why the Iteration Limit

The Critic→Researcher loop is a feedback cycle. Without a hard cap, a strict critic LLM can loop indefinitely, burning tokens. `max_iterations` (default `2`) is enforced in `route_after_critic()`:

```python
if needs_revision and iteration_count < max_iterations:
    return "iterate"   # → researcher
return "writer"        # always exits
```

The `iterate_node` increments `iteration_count` and does nothing else — keeping the cycle logic fully in the router and testable in isolation.

## Token Budget

`BudgetTracker` is instantiated per-run with `max_tokens=MAX_TOKENS_PER_RUN` (default 50 000). Every node reads accumulated `token_usage["total"]` from state, creates a tracker starting at that total, and raises `BudgetExceeded` if either the headroom check or the post-call record call exceed the ceiling. This surfaces as a clean error in the FastAPI job record rather than an unexpected OpenAI quota exception.

## LLM Fallback Chain

`invoke_with_fallback()` tries models in order:
1. `gpt-4o` (primary)
2. `gpt-4o-mini` (secondary)
3. `claude-3-5-haiku-latest` (tertiary, only if `ANTHROPIC_API_KEY` is set)

Each failure logs `llm_fallback_triggered` via `structlog` with the model name, attempt index, and error.
