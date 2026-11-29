"""Health check endpoint."""

from fastapi import APIRouter

from src.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Return service liveness and active checkpointer backend."""
    settings = get_settings()
    backend = (
        "postgres"
        if settings.DATABASE_URL.startswith(("postgresql://", "postgres://"))
        else "sqlite"
    )
    return {
        "status": "ok",
        "environment": settings.ENVIRONMENT,
        "checkpointer": backend,
    }
