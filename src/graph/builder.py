"""LangGraph workflow builder with persistent checkpointer and node retry policies."""

import sqlite3
from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from src.config import get_settings
from src.graph.nodes.critic import critic_node
from src.graph.nodes.iterate import iterate_node
from src.graph.nodes.planner import planner_node
from src.graph.nodes.researcher import researcher_node
from src.graph.nodes.writer import writer_node
from src.graph.router import route_after_critic
from src.observability.langfuse_client import build_run_config
from src.state import ResearchState

DEFAULT_RETRY_POLICY = RetryPolicy(
    max_attempts=3,
    initial_interval=2.0,
    backoff_factor=2.0,
    max_interval=10.0,
    jitter=True,
)


def _sqlite_path_from_url(database_url: str) -> str:
    """Extract filesystem path from a sqlite:/// URI."""
    if database_url.startswith("sqlite:///"):
        return database_url[len("sqlite:///") :]
    if database_url.startswith("sqlite://"):
        return database_url[len("sqlite://") :]
    return database_url


def get_checkpointer(database_url: str | None = None) -> Any:
    """Create a SqliteSaver (dev) or PostgresSaver (prod) checkpointer."""
    url = database_url or get_settings().DATABASE_URL

    if url.startswith(("postgresql://", "postgres://")):
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg import Connection

        conn = Connection.connect(url, autocommit=True)
        saver = PostgresSaver(conn)
        saver.setup()
        return saver

    from langgraph.checkpoint.sqlite import SqliteSaver

    db_path = _sqlite_path_from_url(url)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    return SqliteSaver(conn)


def build_graph(checkpointer: Any | None = None) -> Any:
    """Build and compile the Multi-Agent Research Analyst StateGraph."""
    cp = checkpointer if checkpointer is not None else get_checkpointer()

    builder = StateGraph(ResearchState)
    builder.add_node("planner", planner_node, retry_policy=DEFAULT_RETRY_POLICY)
    builder.add_node("researcher", researcher_node, retry_policy=DEFAULT_RETRY_POLICY)
    builder.add_node("critic", critic_node, retry_policy=DEFAULT_RETRY_POLICY)
    builder.add_node("iterate", iterate_node)
    builder.add_node("writer", writer_node, retry_policy=DEFAULT_RETRY_POLICY)

    builder.add_edge(START, "planner")
    builder.add_edge("planner", "researcher")
    builder.add_edge("researcher", "critic")
    builder.add_conditional_edges(
        "critic",
        route_after_critic,
        {"iterate": "iterate", "writer": "writer"},
    )
    builder.add_edge("iterate", "researcher")
    builder.add_edge("writer", END)

    return builder.compile(checkpointer=cp)


def invoke_research(
    graph: Any,
    initial_state: ResearchState,
    job_id: str,
) -> dict[str, Any]:
    """Invoke compiled research graph with checkpointer thread_id and Langfuse callbacks."""
    config = build_run_config(job_id=job_id, topic=initial_state.get("topic", ""))
    return graph.invoke(initial_state, config=config)
