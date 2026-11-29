"""FastAPI application entrypoint with lifespan, CORS, and routers."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.job_store import InMemoryJobStore
from api.routes import health, research
from src.config import get_settings
from src.observability.langfuse_client import flush_langfuse, init_langfuse
from src.utils.logger import configure_logging, get_logger

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialize config, logging, Langfuse, and checkpointer tables on startup."""
    settings = get_settings()
    configure_logging(settings.LOG_LEVEL)

    if not settings.OPENAI_API_KEY:
        logger.warning(
            "openai_key_missing",
            message="OPENAI_API_KEY is not set; live research runs will fail.",
        )

    langfuse_client = init_langfuse(settings=settings)
    app.state.langfuse_client = langfuse_client
    app.state.job_store = InMemoryJobStore()

    try:
        from src.graph.builder import get_checkpointer

        app.state.checkpointer = get_checkpointer(settings.DATABASE_URL)
    except Exception as exc:  # noqa: BLE001 — allow API startup in constrained/test envs
        logger.warning("checkpointer_init_deferred", error=str(exc))
        app.state.checkpointer = None

    logger.info("api_startup_complete", environment=settings.ENVIRONMENT)
    try:
        yield
    finally:
        flush_langfuse(langfuse_client)
        logger.info("api_shutdown_complete")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title="Multi-Agent Research Analyst API",
        version="1.0.0",
        description="Production-hardened LangGraph research service with SSE streaming.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(health.router)
    application.include_router(research.router)
    return application


app = create_app()
