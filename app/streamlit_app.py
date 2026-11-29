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

    st.subheader("Model Selection")
    models = [settings.MODEL_NAME, settings.FALLBACK_MODEL, settings.TERTIARY_MODEL]
    st.session_state["selected_model"] = st.selectbox(
        "Primary Model Preference",
        options=models,
        index=models.index(st.session_state["selected_model"])
        if st.session_state["selected_model"] in models
        else 0,
    )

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
