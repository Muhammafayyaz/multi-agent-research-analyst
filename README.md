# 🧠 Multi-Agent Research Analyst

> **Production-hardened LangGraph research pipeline with persistent checkpointing, retry/fallback policies, per-run token budgets, and full Langfuse observability.**

---

## 🎯 Problem → Solution

Vanilla AI research pipelines fail in production in predictable ways: they hang on rate limits, lose state on crashes, blow token budgets silently, and produce hallucinated reports with zero traceability.

This project solves all four:

| Problem | Solution |
|---|---|
| Process crash loses work | `SqliteSaver` / `PostgresSaver` checkpointer — resume by `thread_id` |
| Firecrawl / OpenAI rate limits | `tenacity` retry (3× exp backoff + jitter) + 429 quota logging |
| Runaway LLM costs | `BudgetTracker` per run — raises `BudgetExceeded` and halts |
| No LLM traceability | Langfuse callback handler — one trace per run, nested spans |

---

## 🏗️ Architecture

```mermaid
flowchart TD
    A([START]) --> B[🗂️ Planner\nBreaks topic into 3-5 sub-questions]
    B --> C[🔍 Researcher\nFirecrawl search + scrape + LLM synthesis]
    C --> D[🧐 Critic\nCross-references analysis vs. actual sources]
    D --> E{Needs revision?\nAND under iteration cap?}
    E -- Yes --> F[🔄 Iterate\nIteration counter +1]
    F --> C
    E -- No --> G[✍️ Writer\nStructured Markdown report]
    G --> H([END])
```

**Key differentiator:** Every run uses a **persistent checkpointer** (`SqliteSaver` for dev, `PostgresSaver` for prod) keyed by `job_id`. Kill the process mid-run — resume where it left off with the same `thread_id`. Combined with per-node `RetryPolicy` and a `BudgetTracker` that halts cleanly at the token ceiling, this is the "hard 20%" that most demo pipelines skip.

---

## ⚡ Quickstart

```bash
# 1. Clone and install
git clone <repo-url>
cd multi-agent-research
cp .env.example .env        # populate OPENAI_API_KEY at minimum
make install

# 2. Start the API
make run-api                # → http://localhost:8000

# 3. Start the Streamlit frontend
make run-app                # → http://localhost:8501
```

### Docker (full stack with PostgreSQL)

```bash
cp .env.example .env        # populate API keys
make docker-up              # builds api + streamlit + postgres
# → API:       http://localhost:8000
# → Frontend:  http://localhost:8501
make docker-down
```

---

## 🔑 API Keys

See [docs/API_KEYS_SETUP.md](docs/API_KEYS_SETUP.md) for full instructions.

| Key | Required | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | ✅ Mandatory | Primary + fallback LLM (`gpt-4o` → `gpt-4o-mini`) |
| `FIRECRAWL_API_KEY` | ⭐ Recommended | Web search & clean Markdown scraping |
| `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` | ⚙️ Optional | Nested trace spans & token cost dashboard |
| `ANTHROPIC_API_KEY` | ⚙️ Optional | Tertiary fallback (`claude-3-5-haiku-latest`) |
| `DATABASE_URL` | ⚙️ Optional | Defaults to `sqlite:///./checkpoints.db` |

---

## 🤖 How It Works — Agent by Agent

### 1. 🗂️ Planner
Calls the primary LLM (with fallback chain) to decompose the topic into **3–5 specific, web-searchable sub-questions**. Validates the count — raises `ValueError` if fewer than 3 are returned (triggering `RetryPolicy`).

### 2. 🔍 Researcher
For each sub-question:
- Calls `search_and_scrape()` → Firecrawl `/search` to discover URLs
- **Deduplicates URLs** before scraping (saves credits)
- Scrapes top URLs with `formats=["markdown"]`
- Chunks oversized pages (`chunk_if_needed`, 4k-token proxy)
- Synthesises findings with LLM, tracking citation URLs
- Checks `BudgetTracker` *before* each LLM call

### 3. 🧐 Critic
Cross-references the researcher's analysis against **actual scraped `search_results`** — not LLM memory. Returns `needs_revision`, `confidence_score` (0–100), and `unsupported_claims`. If revision is needed **and** `iteration_count < max_iterations`, routes back to Researcher.

### 4. ✍️ Writer
Produces a structured Markdown report:
```
# Research Report: {topic}
## Introduction  ## Key Findings  ## Analysis
## Contradictions  ## Conclusion  ## References
Confidence Score: {score}/100
```

---

## 📡 REST API

See [docs/API_EXAMPLES.md](docs/API_EXAMPLES.md) for `curl`, Python polling, and JavaScript SSE examples.

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Liveness + checkpointer type |
| `/research` | POST | Submit job → 202 Accepted |
| `/research/{job_id}` | GET | Full lifecycle snapshot |
| `/research/{job_id}/stream` | GET | SSE stream with 15s heartbeat |

---

## 📊 Observability

[Langfuse](https://langfuse.com) traces are created per run with:
- **`trace_id` / `session_id`** = `job_id` for easy lookup
- **`tags`** = `["research", <topic_keyword>]`
- **Nested spans**: `planner_node` → `researcher_node` → `critic_node` → `writer_node`

```
[Screenshot Placeholder: Langfuse Trace Waterfall]
```

See [docs/OBSERVABILITY.md](docs/OBSERVABILITY.md) for setup and what to look for.

---

## 🧪 Testing

```bash
make test   # pytest + --cov=src --cov=api (target ≥70% on Linux/CI)
make lint   # ruff check + ruff format --check
```

| Test File | Tests | Coverage Target |
|---|---|---|
| `test_graph.py` | Graph compilation, router, cycle-bound | graph + router |
| `test_nodes.py` | Planner / Critic / Writer (mocked LLM) | node logic |
| `test_tools.py` | Firecrawl dedup, 429 handling, chunking | tools |
| `test_api.py` | Health, 202, 404, 422, SSE terminal frame | api routes |
| `test_resilience.py` | Retry, budget, fallback chain | resilience |
| `test_observability.py` | Langfuse init / graceful degradation | observability |

---

## 🗺️ Roadmap

- [ ] Redis-backed `JobStore` for multi-worker deployments
- [ ] `PostgresSaver` crash-recovery integration test
- [ ] Model Card with token cost benchmarks per topic type
- [ ] DuckDuckGo fallback scraper (no Firecrawl key required)
- [ ] Streaming report chunks to SSE (partial `final_report` frames)

---

## 📂 Project Structure

```
multi-agent-research/
├── src/
│   ├── config.py               # Pydantic Settings
│   ├── state.py                # ResearchState TypedDict
│   ├── graph/
│   │   ├── builder.py          # build_graph() + invoke_research()
│   │   ├── nodes/              # planner, researcher, critic, writer, iterate
│   │   └── router.py           # route_after_critic()
│   ├── tools/
│   │   └── firecrawl_tool.py   # search_and_scrape, extract_structured
│   ├── observability/
│   │   └── langfuse_client.py  # init_langfuse, get_callback_handler, build_run_config
│   ├── resilience/
│   │   ├── retry.py            # retry_policy, fallback_llm_chain, invoke_with_fallback
│   │   └── budget.py           # BudgetTracker, BudgetExceeded
│   └── utils/logger.py         # structlog JSON logger
├── api/
│   ├── main.py                 # FastAPI app + lifespan
│   ├── job_store.py            # InMemoryJobStore (RedisJobStore stub)
│   ├── schemas.py              # Pydantic request/response models
│   └── routes/                 # health.py, research.py (SSE)
├── app/streamlit_app.py        # 4-page Streamlit frontend
├── tests/                      # 22 unit + integration tests
├── docker/                     # Dockerfile + docker-compose.yml
├── docs/                       # API_KEYS_SETUP, ARCHITECTURE, OBSERVABILITY, API_EXAMPLES
├── .github/workflows/ci.yml    # lint + test (≥70% cov) + docker build
├── requirements.txt            # Pinned PyPI versions
├── Makefile                    # install, test, lint, run-api, run-app, docker-*
└── DECISIONS.md                # 5+ Architecture Decision Records
```

---

## 📄 License

MIT — see [LICENSE](LICENSE).
