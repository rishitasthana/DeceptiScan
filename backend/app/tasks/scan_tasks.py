"""Celery background tasks for asynchronous scan processing."""

from __future__ import annotations

import asyncio

import structlog

from app.celery_app import celery_app
from app.database import close_db, connect_db
from app.models.scan import FullAnalysisRequest
from app.services.scan_service import persist_scan, run_full_scan

logger = structlog.get_logger(__name__)


async def _scan_and_store(request: FullAnalysisRequest) -> dict:
    """Run one scan with a database connection bound to this event loop."""
    await connect_db()
    try:
        scan = await run_full_scan(request)
        await persist_scan(scan)
        return {"scan_id": scan.scan_id, "risk_score": scan.risk_score.score}
    finally:
        await close_db()


@celery_app.task(bind=True, max_retries=3, default_retry_delay=60)
def async_full_scan(self, domain: str, text: str, screenshot_b64: str | None = None) -> dict:
    """Celery task to run a full dark pattern scan asynchronously.

    Useful for processing scans initiated from webhook callbacks or batch jobs
    without blocking the HTTP request/response cycle.

    Args:
        domain: The website domain to scan.
        text: Raw T&C text extracted from the page.
        screenshot_b64: Optional base64-encoded screenshot.

    Returns:
        Dict with scan_id and risk score on success.
    """
    # Invalid input fails here, outside the retry, because retrying cannot fix it.
    request = FullAnalysisRequest(text=text, screenshot_b64=screenshot_b64, domain=domain)
    try:
        return asyncio.run(_scan_and_store(request))
    except Exception as exc:
        logger.error("Async scan failed", domain=domain, error=str(exc))
        raise self.retry(exc=exc)
