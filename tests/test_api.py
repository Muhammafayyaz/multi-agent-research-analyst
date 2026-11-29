"""API tests for health, job lifecycle, validation, and SSE streaming."""

from unittest.mock import patch

import httpx
import pytest

from api.main import create_app


@pytest.fixture
def app_instance():
    app = create_app()
    return app


@pytest.mark.asyncio
async def test_health_endpoint(app_instance):
    async with app_instance.router.lifespan_context(app_instance):
        transport = httpx.ASGITransport(app=app_instance)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_create_job_returns_202(app_instance):
    async with app_instance.router.lifespan_context(app_instance):
        transport = httpx.ASGITransport(app=app_instance)
        with patch("api.routes.research._execute_research_job") as mock_exec:
            mock_exec.return_value = None
            async with httpx.AsyncClient(
                transport=transport, base_url="http://test"
            ) as client:
                resp = await client.post(
                    "/research",
                    json={"topic": "Quantum Computing", "max_iterations": 2},
                )
    assert resp.status_code == 202
    body = resp.json()
    assert "job_id" in body
    assert body["status"] == "pending"
    assert body["stream_url"].endswith("/stream")


@pytest.mark.asyncio
async def test_get_invalid_job_id_returns_404(app_instance):
    async with app_instance.router.lifespan_context(app_instance):
        transport = httpx.ASGITransport(app=app_instance)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            resp = await client.get("/research/non-existent-job-id")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_validation_short_topic_returns_422(app_instance):
    async with app_instance.router.lifespan_context(app_instance):
        transport = httpx.ASGITransport(app=app_instance)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            resp = await client.post(
                "/research", json={"topic": "AI", "max_iterations": 2}
            )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_sse_stream_terminal_frame(app_instance):
    async with app_instance.router.lifespan_context(app_instance):
        job_store = app_instance.state.job_store
        record = job_store.create(
            job_id="term-job-1", topic="AI in Healthcare", max_iterations=2
        )
        job_store.update(job_id="term-job-1", status="completed", confidence_score=90)
        record.terminal_event = {
            "event": "job_completed",
            "job_id": "term-job-1",
            "status": "completed",
            "confidence_score": 90,
        }

        transport = httpx.ASGITransport(app=app_instance)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            resp = await client.get("/research/term-job-1/stream")

    assert resp.status_code == 200
    assert "event: job_completed" in resp.text
    assert '"confidence_score": 90' in resp.text
