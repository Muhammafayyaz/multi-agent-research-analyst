"""Quota-aware Firecrawl search, scrape, and structured extraction tools."""

import time
from typing import Any
from urllib.parse import urlparse, urlunparse

from src.config import Settings, get_settings
from src.resilience.retry import retry_policy
from src.utils.logger import get_logger

logger = get_logger(__name__)


class RateLimitError(Exception):
    """Raised when Firecrawl returns HTTP 429 rate limit."""


def estimate_tokens(text: str) -> int:
    """Cheap token proxy (~4 characters per token)."""
    if not text:
        return 0
    return max(1, len(text) // 4)


def chunk_if_needed(text: str, max_tokens: int = 4000) -> list[str]:
    """Split text into chunks that stay within max_tokens (using chars/4 proxy)."""
    if not text:
        return []
    max_chars = max(4, max_tokens * 4)
    if len(text) <= max_chars:
        return [text]

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            split_at = text.rfind("\n", start, end)
            if split_at > start:
                end = split_at + 1
        chunks.append(text[start:end])
        start = end
    return chunks


def _normalize_url(url: str) -> str:
    """Normalize URL for deduplication (strip trailing slash and fragment)."""
    parsed = urlparse(url.strip())
    path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            parsed.params,
            parsed.query,
            "",
        )
    )


def _is_rate_limit_error(exc: BaseException) -> bool:
    """Detect HTTP 429 / rate limit errors from Firecrawl SDK exceptions."""
    msg = str(exc).lower()
    status = getattr(exc, "status_code", None) or getattr(exc, "status", None)
    return (
        status == 429
        or "429" in msg
        or "rate limit" in msg
        or "too many requests" in msg
    )


def _get_firecrawl_client(settings: Settings | None = None) -> Any:
    """Instantiate FirecrawlApp if FIRECRAWL_API_KEY is configured."""
    cfg = settings or get_settings()
    if not cfg.FIRECRAWL_API_KEY:
        return None
    from firecrawl import FirecrawlApp

    return FirecrawlApp(api_key=cfg.FIRECRAWL_API_KEY)


@retry_policy(max_attempts=3)
def _call_search(client: Any, query: str, limit: int) -> Any:
    """Execute Firecrawl /search with retry + 429 quota logging."""
    try:
        return client.search(query, limit=limit)
    except Exception as exc:
        if _is_rate_limit_error(exc):
            logger.warning(
                "firecrawl_rate_limited",
                operation="search",
                query=query,
                error=str(exc),
            )
            raise RateLimitError(str(exc)) from exc
        raise


@retry_policy(max_attempts=3)
def _call_scrape(client: Any, url: str, timeout: int) -> Any:
    """Execute Firecrawl /scrape with retry + 429 quota logging."""
    try:
        return client.scrape(url, formats=["markdown"], timeout=timeout * 1000)
    except Exception as exc:
        if _is_rate_limit_error(exc):
            logger.warning(
                "firecrawl_rate_limited",
                operation="scrape",
                url=url,
                error=str(exc),
            )
            raise RateLimitError(str(exc)) from exc
        raise


def _extract_search_items(raw: Any) -> list[dict[str, Any]]:
    """Normalize Firecrawl search response across SDK versions."""
    if raw is None:
        return []
    if isinstance(raw, dict):
        items = raw.get("data") or raw.get("web") or raw.get("results") or []
    else:
        items = (
            getattr(raw, "data", None)
            or getattr(raw, "web", None)
            or getattr(raw, "results", None)
            or []
        )

    normalized: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict):
            normalized.append(item)
        else:
            normalized.append(
                {
                    "url": getattr(item, "url", ""),
                    "title": getattr(item, "title", ""),
                    "markdown": getattr(item, "markdown", ""),
                }
            )
    return normalized


def _extract_markdown(scraped: Any) -> tuple[str, str]:
    """Return (title, markdown) from a Firecrawl scrape response."""
    if isinstance(scraped, dict):
        data = scraped.get("data", scraped)
        title = data.get("metadata", {}).get("title", "") or data.get("title", "")
        markdown = data.get("markdown", "")
        return title, markdown

    title = ""
    meta = getattr(scraped, "metadata", None)
    if meta is not None:
        title = getattr(meta, "title", "") or ""
    title = title or getattr(scraped, "title", "") or ""
    markdown = getattr(scraped, "markdown", "") or ""
    return title, markdown


def search_and_scrape(
    query: str,
    limit: int = 5,
    client: Any = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Search URLs via Firecrawl, deduplicate before scraping, and return markdown results."""
    cfg = settings or get_settings()
    fc = client if client is not None else _get_firecrawl_client(cfg)
    if fc is None:
        logger.warning("firecrawl_key_missing", query=query)
        return []

    logger.info(
        "firecrawl_quota_estimate",
        operation="search_and_scrape",
        query=query,
        estimated_credits=1 + limit,
    )

    raw_search = _call_search(fc, query=query, limit=limit * 2)
    candidates = _extract_search_items(raw_search)

    seen_urls: set[str] = set()
    unique_items: list[dict[str, Any]] = []
    for item in candidates:
        url = item.get("url", "")
        if not url:
            continue
        norm = _normalize_url(url)
        if norm in seen_urls:
            continue
        seen_urls.add(norm)
        unique_items.append(item)
        if len(unique_items) >= limit:
            break

    logger.info(
        "firecrawl_urls_deduplicated",
        query=query,
        candidate_count=len(candidates),
        unique_count=len(unique_items),
        estimated_scrape_credits=len(unique_items),
    )

    results: list[dict[str, Any]] = []
    for item in unique_items:
        url = item["url"]
        try:
            scraped = _call_scrape(fc, url=url, timeout=cfg.FIRECRAWL_TIMEOUT)
            title, markdown = _extract_markdown(scraped)
            final_title = title or item.get("title", "") or url
            final_md = markdown or item.get("markdown", "")
            results.append(
                {
                    "url": url,
                    "title": final_title,
                    "markdown": final_md,
                    "token_estimate": estimate_tokens(final_md),
                }
            )
        except Exception as exc:  # noqa: BLE001 — partial failure tolerance
            logger.warning(
                "firecrawl_scrape_partial_failure",
                url=url,
                error=str(exc),
            )
            continue

    return results


@retry_policy(max_attempts=3)
def extract_structured(
    urls: list[str],
    schema: dict[str, Any],
    client: Any = None,
    settings: Settings | None = None,
    poll_interval: float = 2.0,
    max_polls: int = 15,
) -> dict[str, Any]:
    """Extract structured JSON from URLs via Firecrawl /extract v2 with async polling."""
    cfg = settings or get_settings()
    fc = client if client is not None else _get_firecrawl_client(cfg)
    if fc is None:
        logger.warning("firecrawl_key_missing", operation="extract_structured")
        return {"success": False, "data": {}}

    logger.info("firecrawl_quota_estimate", operation="extract", url_count=len(urls))

    try:
        response = fc.extract(urls=urls, schema=schema)
    except Exception as exc:
        if _is_rate_limit_error(exc):
            logger.warning(
                "firecrawl_rate_limited", operation="extract", error=str(exc)
            )
            raise RateLimitError(str(exc)) from exc
        raise

    if isinstance(response, dict) and response.get("id") and not response.get("data"):
        job_id = response["id"]
        for _ in range(max_polls):
            status_resp = fc.get_extract_status(job_id)
            if (
                isinstance(status_resp, dict)
                and status_resp.get("status") == "completed"
            ):
                return status_resp
            if isinstance(status_resp, dict) and status_resp.get("status") == "failed":
                return status_resp
            time.sleep(poll_interval)
        return {"success": False, "error": "Extract polling timed out", "id": job_id}

    if isinstance(response, dict):
        return response
    return {"success": True, "data": getattr(response, "data", response)}
