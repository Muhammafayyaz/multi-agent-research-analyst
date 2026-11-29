# API Keys & Environment Setup

This guide explains how to obtain and configure the required and optional API keys for the Multi-Agent Research Analyst.

## 1. OpenAI (`OPENAI_API_KEY`) — **Mandatory**

Used as the primary (`gpt-4o`) and secondary fallback (`gpt-4o-mini`) LLM.

1. Sign in at [platform.openai.com](https://platform.openai.com/).
2. Navigate to **API Keys** → **Create new secret key**.
3. Copy the key (`sk-...`) into `.env`:
   ```env
   OPENAI_API_KEY=sk-...
   ```

## 2. Firecrawl (`FIRECRAWL_API_KEY`) — **Recommended**

Used for web search (`/search`), clean Markdown scraping (`/scrape`), and structured extraction (`/extract`). Free tier keys work out of the box.

1. Sign up at [firecrawl.dev](https://www.firecrawl.dev/).
2. Copy your API key (`fc-...`) from the dashboard.
3. Add it to `.env`:
   ```env
   FIRECRAWL_API_KEY=fc-...
   ```
   > **Graceful Degradation:** If omitted, the researcher falls back to a local DuckDuckGo + BeautifulSoup scraper where available, or raises a clear configuration warning.

## 3. Langfuse (`LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`) — **Optional**

Used for nested trace spans, token cost tracking, and latency debugging.

1. Create a project at [cloud.langfuse.com](https://cloud.langfuse.com/) (or self-host).
2. Go to **Settings → API Keys → Create new API keys**.
3. Add to `.env`:
   ```env
   LANGFUSE_PUBLIC_KEY=pk-lf-...
   LANGFUSE_SECRET_KEY=sk-lf-...
   LANGFUSE_HOST=https://cloud.langfuse.com
   ```
   > **Graceful Degradation:** If omitted, tracing is disabled and `structlog` continues emitting structured JSON logs with `job_id` correlation IDs.

## 4. Anthropic (`ANTHROPIC_API_KEY`) — **Optional**

Enables the tertiary fallback model (`claude-3-5-haiku-latest`) if both OpenAI primary and secondary models fail.

```env
ANTHROPIC_API_KEY=sk-ant-...
```

## 5. Checkpointer Database (`DATABASE_URL`)

- **Local Development (default):**
  ```env
  DATABASE_URL=sqlite:///./checkpoints.db
  ```
- **Production (PostgreSQL):**
  ```env
  DATABASE_URL=postgresql://postgres:postgres@localhost:5432/research_analyst
  ```
