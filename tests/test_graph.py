"""Unit tests for LangGraph state, compilation, checkpointer, and bounded routing."""

import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver

from src.graph.builder import build_graph
from src.graph.nodes.iterate import iterate_node
from src.graph.router import route_after_critic
from src.state import ResearchState


def _base_state(**overrides) -> ResearchState:
    state: ResearchState = {
        "topic": "Quantum computing error correction",
        "sub_questions": [],
        "search_results": [],
        "analysis": "",
        "critic_feedback": "",
        "confidence_scores": {"score": 50, "needs_revision": False},
        "final_report": "",
        "citations": [],
        "current_step": "init",
        "iteration_count": 0,
        "max_iterations": 2,
        "token_usage": {"prompt": 0, "completion": 0, "total": 0},
    }
    state.update(overrides)
    return state


def test_graph_compiles_with_checkpointer():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    saver = SqliteSaver(conn)
    graph = build_graph(checkpointer=saver)

    assert graph is not None
    assert graph.checkpointer is saver
    drawable = graph.get_graph()
    node_names = set(drawable.nodes.keys())
    assert {"planner", "researcher", "critic", "iterate", "writer"}.issubset(node_names)


def test_router_returns_writer_when_max_iterations_reached():
    state = _base_state(
        confidence_scores={"score": 40, "needs_revision": True},
        iteration_count=2,
        max_iterations=2,
    )
    assert route_after_critic(state) == "writer"


def test_router_returns_iterate_when_revision_needed():
    state = _base_state(
        confidence_scores={"score": 40, "needs_revision": True},
        iteration_count=0,
        max_iterations=2,
    )
    assert route_after_critic(state) == "iterate"


def test_graph_has_no_unbounded_cycles():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    saver = SqliteSaver(conn)
    graph = build_graph(checkpointer=saver)

    # Simulate critic always demanding revision: iteration_count must cap at max_iterations
    state = _base_state(
        confidence_scores={"score": 10, "needs_revision": True},
        iteration_count=0,
        max_iterations=2,
    )

    visited = []
    for _ in range(10):
        nxt = route_after_critic(state)
        visited.append(nxt)
        if nxt == "writer":
            break
        state["iteration_count"] = iterate_node(state)["iteration_count"]

    assert visited == ["iterate", "iterate", "writer"]
    assert state["iteration_count"] == 2
    assert graph is not None
