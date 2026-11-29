"""Job state and SSE event queue store with Protocol + InMemory + Redis stub."""

import asyncio
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class JobRecord:
    """In-memory representation of a research job and its SSE stream queue."""

    job_id: str
    topic: str
    max_iterations: int
    status: str = "pending"
    report: str | None = None
    citations: list[dict[str, Any]] | None = None
    confidence_score: int | None = None
    trace_url: str | None = None
    elapsed_seconds: float | None = None
    token_usage: dict[str, Any] | None = None
    error: str | None = None
    queue: asyncio.Queue[dict[str, Any]] = field(
        default_factory=lambda: asyncio.Queue(maxsize=1024)
    )
    terminal_event: dict[str, Any] | None = None


class JobStore(Protocol):
    """Protocol for research job persistence backends."""

    def create(self, job_id: str, topic: str, max_iterations: int) -> JobRecord: ...

    def get(self, job_id: str) -> JobRecord | None: ...

    def update(self, job_id: str, **fields: Any) -> JobRecord | None: ...

    def list_jobs(self) -> list[JobRecord]: ...

    async def publish_event(self, job_id: str, event: dict[str, Any]) -> None: ...


class InMemoryJobStore:
    """Thread/async-safe in-memory JobStore for MVP and single-instance deployments."""

    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}

    def create(self, job_id: str, topic: str, max_iterations: int) -> JobRecord:
        record = JobRecord(job_id=job_id, topic=topic, max_iterations=max_iterations)
        self._jobs[job_id] = record
        return record

    def get(self, job_id: str) -> JobRecord | None:
        return self._jobs.get(job_id)

    def update(self, job_id: str, **fields: Any) -> JobRecord | None:
        record = self._jobs.get(job_id)
        if record is None:
            return None
        for key, value in fields.items():
            if hasattr(record, key):
                setattr(record, key, value)
        return record

    def list_jobs(self) -> list[JobRecord]:
        return list(self._jobs.values())

    async def publish_event(self, job_id: str, event: dict[str, Any]) -> None:
        record = self._jobs.get(job_id)
        if record is None:
            return
        if event.get("event") in {"job_completed", "job_failed"}:
            record.terminal_event = event
        try:
            record.queue.put_nowait(event)
        except asyncio.QueueFull:
            # Drop oldest frame on backpressure so producers never block
            _ = record.queue.get_nowait()
            record.queue.put_nowait(event)


class RedisJobStore:
    """Stub for future Redis-backed distributed JobStore."""

    def __init__(self, redis_url: str) -> None:
        self.redis_url = redis_url
        raise NotImplementedError(
            "RedisJobStore is planned for multi-worker deployments."
        )
