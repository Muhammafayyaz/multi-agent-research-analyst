"""Pydantic request and response schemas for the FastAPI research service."""

from typing import Any

from pydantic import BaseModel, Field


class ResearchRequest(BaseModel):
    """Payload to start a new multi-agent research job."""

    topic: str = Field(..., min_length=5, max_length=500)
    max_iterations: int = Field(default=2, ge=1, le=5)


class JobAcceptedResponse(BaseModel):
    """202 Accepted response returned when a research job is queued."""

    job_id: str
    status: str = "pending"
    status_url: str
    stream_url: str


class ResearchResponse(BaseModel):
    """Full lifecycle snapshot of a research job."""

    job_id: str
    status: str  # pending | running | completed | failed
    topic: str | None = None
    report: str | None = None
    citations: list[dict[str, Any]] | None = None
    confidence_score: int | None = None
    trace_url: str | None = None
    elapsed_seconds: float | None = None
    token_usage: dict[str, Any] | None = None
    error: str | None = None
