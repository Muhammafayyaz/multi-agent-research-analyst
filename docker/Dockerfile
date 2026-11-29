# ── Stage 1: Builder ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir --prefix=/install -r requirements.txt


# ── Stage 2: Runtime ──────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

LABEL org.opencontainers.image.title="Multi-Agent Research Analyst" \
      org.opencontainers.image.description="Production-hardened LangGraph research service" \
      org.opencontainers.image.version="1.0.0"

# Non-root user
RUN useradd --create-home --shell /bin/bash appuser

WORKDIR /app

# Runtime-only system deps (libpq for psycopg)
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpq5 \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from builder
COPY --from=builder /install /usr/local

# Copy application source
COPY src/        ./src/
COPY api/        ./api/
COPY app/        ./app/
COPY .env.example ./.env.example

# Writable checkpoint database directory
RUN mkdir -p /app/data && chown appuser:appuser /app/data

USER appuser

# Health probe uses stdlib only
HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')"

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
