# Architecture Deep Dive

## Full System Architecture

```mermaid
flowchart TD
    subgraph UI["🖥️ Frontend (Streamlit)"]
        SUI["streamlit_app.py\n4 pages: Research · History\nObservability · Settings\nProvider Selector UI"]
    end

    subgraph API["⚡ FastAPI Backend"]
        EP1["POST /research\n→ job accepted (202)"]
        EP2["GET /research/{id}/stream\n→ SSE event stream"]
        EP3["GET /health"]
        JS["JobStore\n(InMemory / Redis)"]
    end

    subgraph PROV["🤖 LLM Provider Layer"]
        P1["OpenAI\ngpt-4o / gpt-4o-mini"]
        P2["OpenAI-Compatible\nGroq · Together · DeepSeek\nLM Studio · Mistral"]
        P3["Ollama\nLocal — llama3.2 · mistral\nphi3 · gemma2"]
        P4["Google Gemini\ngemini-2.0-flash\ngemini-1.5-pro"]
        FB["Fallback Chain\nprimary → gpt-4o-mini\n→ claude-3-5-haiku"]
    end

    subgraph GRAPH["🧠 LangGraph Pipeline (ResearchState)"]
        PL["🗂️ Planner\nLLM → sub_questions ≥3\nRetry 3×"]
        RS["🔍 Researcher\nFirecrawl search+scrape\nURL dedup · 429 handling\nBudgetTracker guard\nLLM synthesis+citations\nRetry 3×"]
        CR["🧐 Critic\nGround-truth cross-ref\nConfidence score 0–100\nRetry 3×"]
        RR{"Router\nneeds_revision AND\niter < max_iter?"}
        IT["🔄 Iterate\niter_count += 1"]
        WR["✍️ Writer\nStructured Markdown report\nRetry 3×"]
    end

    subgraph OBS["📊 Observability"]
        LF["Langfuse\nNested spans per node\n@observe decorator\nFlush on job end"]
    end

    subgraph STORE["💾 Persistence"]
        CKP["Checkpointer\nSqliteSaver (dev)\nPostgresSaver (prod)\nCrash recovery"]
    end

    subgraph SCRAPE["🌐 Web Intelligence"]
        FC["Firecrawl\nsearch_and_scrape()\nextract_structured()\nChunk 4096 token limit\nURL deduplication"]
    end

    %% User flow
    SUI -->|"HTTP POST"| EP1
    SUI -->|"SSE GET"| EP2
    EP1 --> JS
    EP2 --> JS

    %% Graph trigger
    EP1 -->|"asyncio.create_task"| PL

    %% Provider selection
    PROV -->|"invoke_with_fallback()"| PL
    PROV -->|"invoke_with_fallback()"| RS
    PROV -->|"invoke_with_fallback()"| CR
    PROV -->|"invoke_with_fallback()"| WR
    P1 & P2 & P3 & P4 --> FB

    %% Graph flow
    PL --> RS
    RS --> CR
    CR --> RR
    RR -->|"Yes"| IT
    IT --> RS
    RR -->|"No"| WR

    %% Cross-cutting
    PL & RS & CR & WR -->|"@observe spans"| LF
    PL & RS & CR & WR -->|"checkpoint"| CKP
    RS -->|"search_and_scrape"| FC
    WR -->|"final_state"| JS
```

---

## Agent Pipeline (State Graph)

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

---

## LLM Provider Selection Flow

```mermaid
flowchart LR
    ENV["LLM_PROVIDER\nin .env"] --> SWITCH{Provider?}

    SWITCH -->|openai| OAI["ChatOpenAI\ngpt-4o primary\ngpt-4o-mini fallback"]
    SWITCH -->|openai_compatible| COMPAT["ChatOpenAI\ncustom base_url\n+api_key+model"]
    SWITCH -->|ollama| OLL["ChatOpenAI\nbase_url=localhost:11434/v1\napi_key='ollama'"]
    SWITCH -->|gemini| GEM["ChatGoogleGenerativeAI\ngemini-2.0-flash"]

    OAI & COMPAT & OLL & GEM --> CHAIN["fallback_llm_chain()"]

    CHAIN -->|"primary fails"| SAFETY["Safety Net\ngpt-4o-mini if OPENAI_API_KEY\nclaude-haiku if ANTHROPIC_API_KEY"]
    CHAIN -->|"primary OK"| INVOKE["model.invoke(messages)"]
    SAFETY --> INVOKE
```

---

## Data Flow (Sequence)

```mermaid
sequenceDiagram
    participant Client
    participant FastAPI
    participant Graph
    participant LLM as "LLM Provider\n(any of 4)"
    participant Firecrawl
    participant Langfuse
    participant Checkpointer as "SQLite / PostgreSQL"

    Client->>FastAPI: POST /research {topic}
    FastAPI-->>Client: 202 {job_id, stream_url}
    FastAPI->>Graph: asyncio.create_task → invoke_research(job_id)

    Graph->>Checkpointer: save checkpoint (thread_id=job_id)
    Graph->>LLM: planner_node — topic → sub_questions
    LLM-->>Graph: sub_questions JSON (≥3 items)
    Graph->>Langfuse: span: planner_node

    loop For each sub_question
        Graph->>Firecrawl: search_and_scrape(question)
        Firecrawl-->>Graph: [{url, title, markdown}]
    end
    Graph->>LLM: researcher_node — synthesis + citations
    LLM-->>Graph: {analysis, citations}
    Graph->>Langfuse: span: researcher_node
    Graph->>Checkpointer: checkpoint after researcher

    Graph->>LLM: critic_node — cross-reference
    LLM-->>Graph: {needs_revision, confidence_score}
    Graph->>Langfuse: span: critic_node

    alt needs_revision AND iter < max_iter
        Graph->>Graph: iterate_node (iter += 1)
        Graph->>LLM: researcher_node (second pass)
        LLM-->>Graph: {analysis, citations}
    end

    Graph->>LLM: writer_node — final Markdown report
    LLM-->>Graph: Markdown report
    Graph->>Langfuse: span: writer_node + flush trace
    Graph-->>FastAPI: final_state

    Client->>FastAPI: GET /research/{job_id}/stream [SSE]
    FastAPI-->>Client: event: job_started
    FastAPI-->>Client: event: node_completed × N
    FastAPI-->>Client: event: job_completed {report, citations, confidence_score}
```

---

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

`BudgetTracker` is instantiated per-run with `max_tokens=MAX_TOKENS_PER_RUN` (default 50 000). Every node reads accumulated `token_usage["total"]` from state, creates a tracker starting at that total, and raises `BudgetExceeded` if either the headroom check or the post-call record call exceed the ceiling. This surfaces as a clean error in the FastAPI job record rather than an unexpected quota exception.

## LLM Fallback Chain

`invoke_with_fallback()` selects models based on `LLM_PROVIDER`:

| `LLM_PROVIDER` | Primary | Fallback 1 | Fallback 2 |
|---|---|---|---|
| `openai` | gpt-4o | gpt-4o-mini | claude-3-5-haiku *(if key set)* |
| `openai_compatible` | custom model | gpt-4o-mini *(if key set)* | claude-3-5-haiku *(if key set)* |
| `ollama` | local model | gpt-4o-mini *(if key set)* | claude-3-5-haiku *(if key set)* |
| `gemini` | gemini-2.0-flash | gpt-4o-mini *(if key set)* | claude-3-5-haiku *(if key set)* |

Each failure logs `llm_fallback_triggered` via `structlog` with the model name, attempt index, and error.

