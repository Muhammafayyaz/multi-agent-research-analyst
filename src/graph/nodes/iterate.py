"""Iterate node: increments iteration_count and nothing else."""

from src.state import ResearchState


def iterate_node(state: ResearchState) -> dict:
    """Increment iteration_count before looping back to researcher."""
    return {"iteration_count": state.get("iteration_count", 0) + 1}
