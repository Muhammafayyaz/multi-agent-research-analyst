"""Research job submission, status polling, and SSE streaming endpoints."""

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from api.job_store import JobRecord, JobStore
from api.schemas import JobAcceptedResponse, ResearchRequest, ResearchResponse
from src.config import get_settings
from src.observability.langfuse_client import build_run_config
from src.state import ResearchState
from src.utils.logger import bind_job_id, get_logger, unbind_job_id

logger = get_logger(__name__)
router = APIRouter(prefix="/research", tags=["research"])

HEARTBEAT_INTERVAL_SECONDS = 15


def _format_sse(event_name: str, data: dict[str, Any]) -> str:
    """Format a Server-Sent Event frame."""
    return f"event: {event_name}\ndata: {json.dumps(data)}\n\n"


def _get_job_store(request: Request) -> JobStore:
    return request.app.state.job_store


def _run_graph_sync(
    graph: Any,
    initial_state: ResearchState,
    config: dict[str, Any],
    loop: asyncio.AbstractEventLoop,
    job_store: JobStore,
    job_id: str,
) -> dict[str, Any]:
    """Execute compiled LangGraph synchronously in a worker thread and emit node events."""
    final_state: dict[str, Any] = dict(initial_state)
    if hasattr(graph, "stream"):
        for update in graph.stream(initial_state, config=config, stream_mode="updates"):
            if isinstance(update, dict):
                for node_name, node_output in update.items():
                    if isinstance(node_output, dict):
                        final_state.update(node_output)
                    asyncio.run_coroutine_threadsafe(
                        job_store.publish_event(
                            job_id,
                            {
                                "event": "node_completed",
                                "job_id": job_id,
                                "node": node_name,
                                "current_step": final_state.get(
                                    "current_step", node_name
                                ),
                            },
                        ),
                        loop,
                    )
        return final_state

    result = graph.invoke(initial_state, config=config)
    if isinstance(result, dict):
        final_state.update(result)
    return final_state


async def _execute_research_job(
    app: Any,
    job_id: str,
    topic: str,
    max_iterations: int,
) -> None:
    """Background coroutine executing the research graph without blocking the event loop."""
    job_store: JobStore = app.state.job_store
    settings = get_settings()
    start_time = time.monotonic()
    bind_job_id(job_id)

    try:
        job_store.update(job_id, status="running")
        await job_store.publish_event(
            job_id,
            {"event": "job_started", "job_id": job_id, "topic": topic},
        )

        graph = getattr(app.state, "graph", None)
        if graph is None:
            from src.graph.builder import build_graph

            graph = build_graph(checkpointer=getattr(app.state, "checkpointer", None))
            app.state.graph = graph

        initial_state: ResearchState = {
            "topic": topic,
            "sub_questions": [],
            "search_results": [],
            "analysis": "",
            "critic_feedback": "",
            "confidence_scores": {},
            "final_report": "",
            "citations": [],
            "current_step": "init",
            "iteration_count": 0,
            "max_iterations": max_iterations,
            "token_usage": {"prompt": 0, "completion": 0, "total": 0},
        }
        config = build_run_config(job_id=job_id, topic=topic, settings=settings)
        loop = asyncio.get_running_loop()

        final_state = await asyncio.to_thread(
            _run_graph_sync,
            graph,
            initial_state,
            config,
            loop,
            job_store,
            job_id,
        )

        elapsed = round(time.monotonic() - start_time, 3)
        confidence = (final_state.get("confidence_scores") or {}).get("score")
        trace_url = (
            f"{settings.LANGFUSE_HOST.rstrip('/')}/trace/{job_id}"
            if settings.LANGFUSE_PUBLIC_KEY
            else None
        )

        job_store.update(
            job_id,
            status="completed",
            report=final_state.get("final_report"),
            citations=final_state.get("citations", []),
            confidence_score=confidence,
            trace_url=trace_url,
            elapsed_seconds=elapsed,
            token_usage=final_state.get("token_usage"),
        )
        await job_store.publish_event(
            job_id,
            {
                "event": "job_completed",
                "job_id": job_id,
                "status": "completed",
                "confidence_score": confidence,
                "elapsed_seconds": elapsed,
                "trace_url": trace_url,
            },
        )
        logger.info("research_job_completed", elapsed_seconds=elapsed)
    except Exception as exc:  # noqa: BLE001 — record terminal failure on job
        elapsed = round(time.monotonic() - start_time, 3)
        logger.error("research_job_failed", error=str(exc), elapsed_seconds=elapsed)
        job_store.update(
            job_id,
            status="failed",
            error=str(exc),
            elapsed_seconds=elapsed,
        )
        await job_store.publish_event(
            job_id,
            {
                "event": "job_failed",
                "job_id": job_id,
                "status": "failed",
                "error": str(exc),
                "elapsed_seconds": elapsed,
            },
        )
    finally:
        unbind_job_id()


@router.post(
    "", status_code=status.HTTP_202_ACCEPTED, response_model=JobAcceptedResponse
)
async def create_research_job(
    payload: ResearchRequest,
    request: Request,
) -> JobAcceptedResponse:
    """Submit an asynchronous research job and return 202 with polling & stream URLs."""
    job_store = _get_job_store(request)
    job_id = str(uuid.uuid4())
    job_store.create(
        job_id=job_id, topic=payload.topic, max_iterations=payload.max_iterations
    )

    asyncio.create_task(
        _execute_research_job(
            request.app,
            job_id=job_id,
            topic=payload.topic,
            max_iterations=payload.max_iterations,
        )
    )

    return JobAcceptedResponse(
        job_id=job_id,
        status="pending",
        status_url=f"/research/{job_id}",
        stream_url=f"/research/{job_id}/stream",
    )


@router.get("/{job_id}", response_model=ResearchResponse)
async def get_research_job(job_id: str, request: Request) -> ResearchResponse:
    """Return the full lifecycle snapshot of a research job."""
    job_store = _get_job_store(request)
    record = job_store.get(job_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Job not found"
        )

    return ResearchResponse(
        job_id=record.job_id,
        status=record.status,
        topic=record.topic,
        report=record.report,
        citations=record.citations,
        confidence_score=record.confidence_score,
        trace_url=record.trace_url,
        elapsed_seconds=record.elapsed_seconds,
        token_usage=record.token_usage,
        error=record.error,
    )


async def _sse_generator(record: JobRecord) -> AsyncIterator[str]:
    """Stream SSE frames with 15s heartbeat and single-frame terminal replay."""
    if record.status in {"completed", "failed"}:
        terminal = record.terminal_event or {
            "event": "job_completed" if record.status == "completed" else "job_failed",
            "job_id": record.job_id,
            "status": record.status,
            "error": record.error,
        }
        yield _format_sse(terminal["event"], terminal)
        return

    while True:
        try:
            event = await asyncio.wait_for(
                record.queue.get(),
                timeout=HEARTBEAT_INTERVAL_SECONDS,
            )
            event_name = event.get("event", "message")
            yield _format_sse(event_name, event)
            if event_name in {"job_completed", "job_failed"}:
                return
        except TimeoutError:
            yield ": heartbeat\n\n"


@router.get("/{job_id}/stream")
async def stream_research_job(job_id: str, request: Request) -> StreamingResponse:
    """Stream real-time SSE progress events for a research job."""
    job_store = _get_job_store(request)
    record = job_store.get(job_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Job not found"
        )

    return StreamingResponse(
        _sse_generator(record),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
