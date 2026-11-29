"""Streamlit 4-page frontend for the Multi-Agent Research Analyst."""

import json
import os
from typing import Any

import httpx
import streamlit as st

from src.config import get_settings
from src.observability.langfuse_client import init_langfuse

st.set_page_config(
    page_title="Multi-Agent Research Analyst",
    page_icon="🔬",
    layout="wide",
)

# Indigo/blue theme styling
st.markdown(
    """
    <style>
    .stApp {
        background-color: #f8faff;
    }
    h1, h2, h3 {
        color: #1e3a8a;
    }
    div.stButton > button[kind="primary"] {
        background-color: #4f46e5;
        border-color: #4f46e5;
        color: #ffffff;
    }
    div.stButton > button[kind="primary"]:hover {
        background-color: #4338ca;
        border-color: #4338ca;
    }
    .trace-btn {
        display: inline-block;
        padding: 0.45rem 0.9rem;
        background-color: #2563eb;
        color: #ffffff !important;
        border-radius: 0.4rem;
        text-decoration: none;
        font-weight: 600;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _init_session_state() -> None:
    settings = get_settings()
    if "history" not in st.session_state:
        st.session_state["history"] = []
    if "api_base_url" not in st.session_state:
        st.session_state["api_base_url"] = os.getenv(
            "API_BASE_URL", settings.API_BASE_URL
        )
    if "selected_model" not in st.session_state:
        st.session_state["selected_model"] = settings.MODEL_NAME


def _render_report_view(job: dict[str, Any]) -> None:
    """Render completed report, metrics, View Trace button, and citations table."""
    col1, col2, col3, col4 = st.columns([1, 1, 1, 1])
    with col1:
        score = job.get("confidence_score")
        st.metric("Confidence Score", f"{score}/100" if score is not None else "N/A")
    with col2:
        usage = job.get("token_usage") or {}
        st.metric("Total Tokens", f"{usage.get('total', 0):,}")
    with col3:
        elapsed = job.get("elapsed_seconds")
        st.metric("Latency", f"{elapsed:.2f}s" if elapsed is not None else "N/A")
    with col4:
        trace_url = job.get("trace_url")
        if trace_url:
            st.link_button("🔍 View Trace", trace_url, use_container_width=True)
        else:
            st.button(
                "🔍 View Trace (Disabled)", disabled=True, use_container_width=True
            )

    st.markdown(job.get("report") or "_No report generated._")

    citations = job.get("citations") or []
    if citations:
        st.subheader("📚 Citations")
        st.dataframe(citations, use_container_width=True)


def page_new_research(api_base: str) -> None:
    st.title("🔬 New Research")
    st.caption(
        "Production-hardened LangGraph research pipeline with SSE live progress."
    )

    topic = st.text_input(
        "Research Topic",
        placeholder="e.g., Impact of solid-state batteries on EV adoption in 2026",
    )
    max_iterations = st.slider(
        "Max Critic→Researcher Iterations", min_value=1, max_value=5, value=2
    )

    if st.button("Start Research", type="primary", disabled=len(topic.strip()) < 5):
        try:
            with httpx.Client(timeout=30.0) as client:
                post_resp = client.post(
                    f"{api_base}/research",
                    json={"topic": topic.strip(), "max_iterations": max_iterations},
                )
                post_resp.raise_for_status()
                accepted = post_resp.json()

            job_id = accepted["job_id"]
            stream_url = f"{api_base}{accepted['stream_url']}"
            status_url = f"{api_base}{accepted['status_url']}"

            with (
                st.status(f"Running job `{job_id}`...", expanded=True) as status_box,
                httpx.Client(timeout=None) as stream_client,
                stream_client.stream("GET", stream_url) as sse_resp,
            ):
                sse_resp.raise_for_status()
                current_event = "message"
                for line in sse_resp.iter_lines():
                    if line.startswith("event:"):
                        current_event = line.split(":", 1)[1].strip()
                    elif line.startswith("data:"):
                        payload = json.loads(line.split(":", 1)[1].strip())
                        if current_event == "job_started":
                            status_box.write("🚀 Job started")
                        elif current_event == "node_completed":
                            node = payload.get("node", "unknown")
                            step = payload.get("current_step", node)
                            status_box.update(label=f"Step: {step}")
                            status_box.write(f"✅ Completed node: `{node}`")
                        elif current_event == "job_completed":
                            status_box.update(
                                label="✅ Research completed!", state="complete"
                            )
                            break
                        elif current_event == "job_failed":
                            err = payload.get("error", "Unknown error")
                            status_box.update(label=f"❌ Failed: {err}", state="error")
                            break

            with httpx.Client(timeout=15.0) as client:
                final_resp = client.get(status_url)
                final_resp.raise_for_status()
                job_data = final_resp.json()

            st.session_state["history"].insert(0, job_data)
            if job_data.get("status") == "completed":
                _render_report_view(job_data)
            else:
                st.error(f"Job failed: {job_data.get('error', 'Unknown error')}")
        except Exception as exc:  # noqa: BLE001 — surface API errors in UI
            st.error(f"Unable to run research job: {exc}")


def page_history() -> None:
    st.title("📜 Research History")
    history: list[dict[str, Any]] = st.session_state.get("history", [])
    if not history:
        st.info(
            "No completed research jobs in this session yet. Start one on the New Research page."
        )
        return

    labels = [
        f"[{j.get('status', 'unknown').upper()}] {j.get('topic', j.get('job_id'))} ({j.get('job_id', '')[:8]})"
        for j in history
    ]
    selected_idx = st.selectbox(
        "Select a past job", range(len(history)), format_func=lambda i: labels[i]
    )
    job = history[selected_idx]

    if job.get("report"):
        st.download_button(
            label="⬇️ Download Report (.md)",
            data=job["report"],
            file_name=f"research_{job.get('job_id', 'report')[:8]}.md",
            mime="text/markdown",
        )
    _render_report_view(job)


def page_observability() -> None:
    st.title("📊 Observability")
    settings = get_settings()
    history: list[dict[str, Any]] = st.session_state.get("history", [])

    total_jobs = len(history)
    tokens = [int((j.get("token_usage") or {}).get("total", 0)) for j in history]
    latencies = [
        float(j["elapsed_seconds"])
        for j in history
        if j.get("elapsed_seconds") is not None
    ]

    avg_tokens = round(sum(tokens) / total_jobs, 1) if total_jobs else 0.0
    avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else 0.0

    c1, c2, c3 = st.columns(3)
    c1.metric("Total Jobs (Session)", total_jobs)
    c2.metric("Avg Tokens / Job", f"{avg_tokens:,.1f}")
    c3.metric("Avg Latency (s)", f"{avg_latency:.2f}s")

    st.subheader("Langfuse Trace Dashboard")
    st.markdown(
        f"""
        1. Open **[Langfuse Dashboard]({settings.LANGFUSE_HOST})**.
        2. Go to **Tracing → Traces** and filter by tag `research` or `session_id = <job_id>`.
        3. Inspect nested spans (`planner_node` → `researcher_node` → `critic_node` → `writer_node`) for:
           - Firecrawl 429 rate-limit retries
           - LLM fallback triggers (`gpt-4o` → `gpt-4o-mini` → `claude-3-5-haiku-latest`)
           - Token consumption against `MAX_TOKENS_PER_RUN` (`{settings.MAX_TOKENS_PER_RUN:,}`)
        """
    )


def page_settings(api_base: str) -> None:
    st.title("⚙️ Settings")
    settings = get_settings()

    st.subheader("Configuration (Masked Secrets)")
    st.json(settings.masked_summary())

    # ── LLM Provider Selector ─────────────────────────────────────────────────
    st.divider()
    st.subheader("🤖 LLM Provider")

    provider_labels = {
        "openai": "🟢 OpenAI  (gpt-4o / gpt-4o-mini)",
        "openai_compatible": "🔵 OpenAI-Compatible  (Groq, Together AI, DeepSeek, LM Studio…)",
        "ollama": "🟠 Ollama  (local, free)",
        "gemini": "🔴 Google Gemini  (gemini-2.0-flash)",
    }
    provider_keys = list(provider_labels.keys())
    current_provider = settings.LLM_PROVIDER if settings.LLM_PROVIDER in provider_keys else "openai"
    selected_provider = st.selectbox(
        "Active LLM Provider",
        options=provider_keys,
        format_func=lambda k: provider_labels[k],
        index=provider_keys.index(current_provider),
        help="Set LLM_PROVIDER in your .env to persist this choice.",
    )

    # Context-sensitive provider details
    if selected_provider == "openai":
        st.info(
            f"**Primary model:** `{settings.MODEL_NAME}`  \n"
            f"**Fallback model:** `{settings.FALLBACK_MODEL}`  \n"
            f"**Tertiary model:** `{settings.TERTIARY_MODEL}` (Anthropic, if key set)"
        )
        key_set = bool(settings.OPENAI_API_KEY)
        st.metric("OPENAI_API_KEY", "✅ Set" if key_set else "❌ Not set")

    elif selected_provider == "openai_compatible":
        st.info(
            "Works with **Groq**, **Together AI**, **DeepSeek**, **LM Studio**, "
            "**Mistral**, and any OpenAI-compatible endpoint."
        )
        col1, col2 = st.columns(2)
        col1.metric("Base URL", settings.OPENAI_COMPATIBLE_BASE_URL or "❌ Not set")
        col2.metric("Model", settings.OPENAI_COMPATIBLE_MODEL)
        col1.metric("API Key", "✅ Set" if settings.OPENAI_COMPATIBLE_API_KEY else "❌ Not set")

        with st.expander("📋 Quick setup examples"):
            st.code(
                "# Groq (fastest inference)\n"
                "OPENAI_COMPATIBLE_BASE_URL=https://api.groq.com/openai/v1\n"
                "OPENAI_COMPATIBLE_API_KEY=gsk_...\n"
                "OPENAI_COMPATIBLE_MODEL=llama3-8b-8192\n\n"
                "# Together AI\n"
                "OPENAI_COMPATIBLE_BASE_URL=https://api.together.xyz/v1\n"
                "OPENAI_COMPATIBLE_API_KEY=...\n"
                "OPENAI_COMPATIBLE_MODEL=meta-llama/Llama-3-8b-chat-hf\n\n"
                "# DeepSeek\n"
                "OPENAI_COMPATIBLE_BASE_URL=https://api.deepseek.com/v1\n"
                "OPENAI_COMPATIBLE_API_KEY=...\n"
                "OPENAI_COMPATIBLE_MODEL=deepseek-chat\n\n"
                "# LM Studio (local)\n"
                "OPENAI_COMPATIBLE_BASE_URL=http://localhost:1234/v1\n"
                "OPENAI_COMPATIBLE_API_KEY=lm-studio\n"
                "OPENAI_COMPATIBLE_MODEL=<your-loaded-model>",
                language="env",
            )

    elif selected_provider == "ollama":
        st.info(
            "Runs entirely **locally** — no API key needed.  \n"
            "Make sure [Ollama](https://ollama.com/download) is running and the model is pulled."
        )
        col1, col2 = st.columns(2)
        col1.metric("Server URL", settings.OLLAMA_BASE_URL)
        col2.metric("Model", settings.OLLAMA_MODEL)

        with st.expander("📋 Ollama quick setup"):
            st.code(
                "# Install Ollama\n"
                "# → https://ollama.com/download\n\n"
                "# Pull a model\n"
                "ollama pull llama3.2\n"
                "ollama pull mistral\n"
                "ollama pull phi3\n\n"
                "# Set in .env\n"
                "LLM_PROVIDER=ollama\n"
                "OLLAMA_BASE_URL=http://localhost:11434\n"
                "OLLAMA_MODEL=llama3.2",
                language="bash",
            )

        # Test Ollama connectivity
        if st.button("🔗 Test Ollama Connection"):
            try:
                resp = httpx.get(f"{settings.OLLAMA_BASE_URL}/api/tags", timeout=5.0)
                if resp.status_code == 200:
                    models_found = [m["name"] for m in resp.json().get("models", [])]
                    st.success(
                        f"✅ Ollama reachable. Models available: `{', '.join(models_found) or 'none pulled yet'}`"
                    )
                else:
                    st.warning(f"Ollama responded with status {resp.status_code}")
            except Exception as exc:  # noqa: BLE001
                st.error(f"Cannot reach Ollama at `{settings.OLLAMA_BASE_URL}`: {exc}")

    elif selected_provider == "gemini":
        st.info(
            f"Uses **Google Gemini** via `langchain-google-genai`.  \n"
            f"Model: `{settings.GEMINI_MODEL}`  \n"
            f"Get your key → [Google AI Studio](https://aistudio.google.com/app/apikey)"
        )
        st.metric("GOOGLE_API_KEY", "✅ Set" if settings.GOOGLE_API_KEY else "❌ Not set")
        st.metric("GEMINI_MODEL", settings.GEMINI_MODEL)

        with st.expander("📋 Gemini quick setup"):
            st.code(
                "# .env\n"
                "LLM_PROVIDER=gemini\n"
                "GOOGLE_API_KEY=AIza...\n"
                "GEMINI_MODEL=gemini-2.0-flash   # or gemini-1.5-pro",
                language="env",
            )

    if selected_provider != current_provider:
        st.warning(
            f"You selected **{selected_provider}**, but the active provider in `.env` is **{current_provider}**.  \n"
            "Update `LLM_PROVIDER` in your `.env` file and restart the app to switch providers."
        )

    # ── Model Selection (OpenAI only) ─────────────────────────────────────────
    if selected_provider == "openai":
        st.divider()
        st.subheader("Model Selection")
        models = [settings.MODEL_NAME, settings.FALLBACK_MODEL, settings.TERTIARY_MODEL]
        st.session_state["selected_model"] = st.selectbox(
            "Primary Model Preference",
            options=models,
            index=models.index(st.session_state["selected_model"])
            if st.session_state["selected_model"] in models
            else 0,
        )

    # ── Connection Checks ─────────────────────────────────────────────────────
    st.divider()
    st.subheader("Connection Checks")
    col1, col2, col3 = st.columns(3)

    with col1:
        if st.button("Test FastAPI Backend"):
            try:
                resp = httpx.get(f"{api_base}/health", timeout=5.0)
                st.success(f"API OK: {resp.json()}")
            except Exception as exc:  # noqa: BLE001
                st.error(f"API unreachable: {exc}")

    with col2:
        if st.button("Test Firecrawl Key"):
            if not settings.FIRECRAWL_API_KEY:
                st.warning("FIRECRAWL_API_KEY is NOT SET.")
            else:
                try:
                    from firecrawl import FirecrawlApp

                    _ = FirecrawlApp(api_key=settings.FIRECRAWL_API_KEY)
                    st.success("Firecrawl client initialized.")
                except Exception as exc:  # noqa: BLE001
                    st.error(f"Firecrawl error: {exc}")

    with col3:
        if st.button("Test Langfuse Key"):
            client = init_langfuse(settings=settings)
            if client is None:
                st.warning("Langfuse keys not configured (gracefully degraded).")
            else:
                st.success(f"Langfuse initialized ({settings.LANGFUSE_HOST}).")


def main() -> None:
    _init_session_state()
    api_base = st.session_state["api_base_url"].rstrip("/")

    with st.sidebar:
        st.title("🧠 Research Analyst")
        page = st.radio(
            "Navigation",
            [
                "🔬 New Research",
                "📜 History",
                "📊 Observability",
                "⚙️ Settings",
            ],
        )
        st.divider()
        st.caption(f"API: `{api_base}`")

    if page == "🔬 New Research":
        page_new_research(api_base)
    elif page == "📜 History":
        page_history()
    elif page == "📊 Observability":
        page_observability()
    else:
        page_settings(api_base)


if __name__ == "__main__":
    main()
