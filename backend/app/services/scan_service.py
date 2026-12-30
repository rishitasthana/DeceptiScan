"""Scan pipeline shared by the HTTP API and the Celery worker."""

from __future__ import annotations

import asyncio
import uuid

import structlog

from app.config import get_settings
from app.database import col_scan_history
from app.models.scan import FullAnalysisRequest, ScanResult
from app.services import rag_service
from app.services.cv_service import get_cv_predictor
from app.services.fusion_service import fuse_results, get_top_patterns
from app.services.nlp_service import get_nlp_predictor
from app.services.privacy_service import redact, redact_scan

logger = structlog.get_logger(__name__)


async def run_full_scan(request: FullAnalysisRequest) -> ScanResult:
    """Run text and, when enabled, screenshot analysis and fuse them into one result.

    Args:
        request: Page text, optional screenshot, and page details.

    Returns:
        The complete ScanResult, not yet stored.
    """
    nlp_results = await asyncio.to_thread(get_nlp_predictor().classify_clauses, request.text)
    cv_results = []
    if request.screenshot_b64 and get_settings().cv_enabled:
        cv_results = await asyncio.to_thread(
            get_cv_predictor().classify_screenshot, request.screenshot_b64
        )

    scan = ScanResult(
        scan_id=str(uuid.uuid4()),
        domain=request.domain or "unknown",
        page_title=request.page_title,
        risk_score=fuse_results(nlp_results, cv_results),
        top_patterns=get_top_patterns(nlp_results, cv_results, top_k=3),
        nlp_results=nlp_results,
        cv_results=cv_results,
        pdf_urls=request.pdf_urls,
    )
    logger.info(
        "Full analysis complete",
        scan_id=scan.scan_id,
        domain=scan.domain,
        risk=scan.risk_score.score,
    )
    return scan


async def persist_scan(scan: ScanResult) -> None:
    """Store a scan in MongoDB with personal data removed.

    Args:
        scan: The completed ScanResult.
    """
    try:
        await col_scan_history().insert_one(redact_scan(scan).model_dump(mode="json"))
        logger.info("Scan persisted", scan_id=scan.scan_id)
    except Exception as exc:
        logger.error("Failed to persist scan", error=str(exc))


async def index_scan(scan: ScanResult) -> None:
    """Index the flagged clauses of a scan for similarity search.

    Args:
        scan: The completed ScanResult.
    """
    flagged = [c for c in scan.nlp_results if any(lbl.value != "clean" for lbl in c.labels)]
    if not flagged:
        return
    try:
        await rag_service.index_clauses(
            [redact(c.text) for c in flagged],
            [
                {"scan_id": scan.scan_id, "domain": scan.domain, "severity": c.severity}
                for c in flagged
            ],
        )
    except Exception as exc:
        logger.warning("Clause indexing failed", error=str(exc))
