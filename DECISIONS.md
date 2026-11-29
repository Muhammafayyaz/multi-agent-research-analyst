# Architecture Decision Records (ADRs)

This document records the key engineering decisions and their rationale.

---

## ADR-001: Why LangGraph over CrewAI / AutoGen

**Status:** Accepted

**Context:** The system needs a directed, stateful agent workflow with conditional branching (Critic→loop), persistent checkpointing, and node-level retry policies — not a conversational multi-agent chat.

**Decision:** Use **LangGraph** (`StateGraph`).

**Consequences:**
- `StateGraph` gives explicit control over node transitions, conditional edges, and state shape via `TypedDict` + `Annotated` reducers.
- Built-in `checkpointer` protocol (`SqliteSaver` / `PostgresSaver`) is first-class — no bolt-on persistence layer needed.
- `RetryPolicy` is a native graph concept, not application-level glue.
- CrewAI's role-based abstraction and AutoGen's conversational model both hide the graph structure that makes this system debuggable and testable in isolation.

---

## ADR-002: Why Firecrawl over Raw `requests` + BeautifulSoup

**Status:** Accepted

**Context:** Research agents need clean Markdown from arbitrary websites — not raw HTML. JavaScript-rendered pages, paywalls, and inconsistent site structures make raw scraping fragile.

**Decision:** Use **Firecrawl** (`/search`, `/scrape`, `/extract`).

**Consequences:**
- Firecrawl returns clean, LLM-ready Markdown, dramatically reducing prompt tokens vs. raw HTML.
- `/search` discovers relevant URLs, `/scrape` extracts content — the pipeline can run entirely without maintaining a browser instance.
- URL deduplication before scraping (`_normalize_url`) reduces credit consumption on the free tier.
- Graceful fallback: if `FIRECRAWL_API_KEY` is absent, `search_and_scrape()` logs a warning and returns `[]`. The Researcher node still runs (with no sources), so the graph doesn't crash.

---

## ADR-003: Checkpointer Choice — SqliteSaver vs PostgresSaver

**Status:** Accepted

**Context:** The checkpointer must be chosen at startup based on `DATABASE_URL`.

**Decision:** Auto-select via `get_checkpointer()`:
- `sqlite:///` → `SqliteSaver` (zero-dependency, file-backed, works in dev and CI)
- `postgresql://` → `PostgresSaver` (concurrent-safe, production-grade)

**Consequences:**
- Dev setup requires no external services.
- Production switch is a single env-var change (`DATABASE_URL=postgresql://...`).
- `PostgresSaver.setup()` is called at API startup to create tables if needed.
- Limitation: `SqliteSaver` with `check_same_thread=False` is safe for single-process use; it is not safe for multi-worker deployments (use `PostgresSaver` there).

---

## ADR-004: Why `MAX_ITERATIONS = 2`

**Status:** Accepted

**Context:** The Critic→Researcher feedback loop provides quality improvement but has a cost: each iteration consumes Firecrawl credits and LLM tokens. An unbounded loop is a denial-of-service vector against the token budget.

**Decision:** Default `MAX_ITERATIONS = 2`, configurable up to `5` via `Settings` / API request payload.

**Consequences:**
- Two iterations is typically sufficient: the first Researcher pass captures the main sources; a second pass (if the Critic flags gaps) can fill specific missing claims.
- The iteration cap is enforced in `route_after_critic()` — not in the Critic prompt — so it cannot be "jailbroken" by a creative LLM response.
- Users can increase it per-job via `max_iterations` in `ResearchRequest` (up to 5) if deeper research is needed.

---

## ADR-005: Why Langfuse for Observability

**Status:** Accepted

**Context:** LLM systems have unique observability needs: token cost per span, LLM latency by model, prompt/completion diffs across iterations, and tool failure rates (Firecrawl 429s).

**Decision:** Use **Langfuse** via `langfuse.langchain.CallbackHandler` passed through `config["callbacks"]`.

**Consequences:**
- One `CallbackHandler` instance propagates automatically through LangChain and LangGraph: graph-level, node-level, and LLM-call-level spans are created without manual instrumentation.
- `trace_id = session_id = job_id` enables exact lookup by API job ID.
- Tags (`["research", topic_keyword]`) enable dashboard filtering by domain.
- Graceful degradation: missing Langfuse keys return `None`; `structlog` JSON logging with `job_id` correlation IDs continues to work.

---

## ADR-006: Why SSE over WebSockets for Streaming

**Status:** Accepted

**Context:** The frontend needs live progress updates (node-by-node) and a final report without polling.

**Decision:** Use **Server-Sent Events** (`text/event-stream`) over WebSockets.

**Consequences:**
- SSE is unidirectional (server → client), which matches the use case exactly.
- 15-second `: heartbeat` comment frames prevent proxy timeouts (nginx, Cloudflare).
- Terminal event replay (reconnect to a finished job → single terminal frame) handles the race between job completion and client connection.
- No WebSocket upgrade handshake, no reconnection library needed in the browser — `EventSource` is native.
