"""Analysis router: /analyze/text, /analyze/screenshot, /analyze/full, /rag/ask."""

from __future__ import annotations

import asyncio

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

from app.config import get_settings
from app.models.scan import (
    FullAnalysisRequest,
    FullAnalysisResponse,
    ScreenshotAnalysisRequest,
    ScreenshotAnalysisResponse,
    TextAnalysisRequest,
    TextAnalysisResponse,
)
from app.security import rate_limit, require_admin
from app.services import rag_service
from app.services.cv_service import InvalidImageError, get_cv_predictor
from app.services.nlp_service import get_nlp_predictor
from app.services.scan_service import index_scan, persist_scan, run_full_scan

router = APIRouter(
    prefix="/analyze",
    tags=["Analysis"],
    dependencies=[Depends(rate_limit("analyze", "analyze_rate_per_minute"))],
)
logger = structlog.get_logger(__name__)


@router.post("/text", response_model=TextAnalysisResponse)
async def analyze_text(request: TextAnalysisRequest) -> TextAnalysisResponse:
    """Run the NLP classifier on raw T&C text and return labeled clauses.

    Args:
        request: TextAnalysisRequest with the raw text.

    Returns:
        TextAnalysisResponse containing a list of LabeledClause objects.
    """
    clauses = await asyncio.to_thread(get_nlp_predictor().classify_clauses, request.text)
    logger.info("Text analysis complete", clauses=len(clauses), domain=request.domain)
    return TextAnalysisResponse(data=clauses, status_code=200)


@router.post("/screenshot", response_model=ScreenshotAnalysisResponse)
async def analyze_screenshot(request: ScreenshotAnalysisRequest) -> ScreenshotAnalysisResponse:
    """Run the CV classifier on a base64-encoded screenshot.

    Args:
        request: ScreenshotAnalysisRequest with the base64 image.

    Returns:
        ScreenshotAnalysisResponse containing a list of UIPattern objects.
    """
    if not get_settings().cv_enabled:
        raise HTTPException(status_code=503, detail="Screenshot analysis is turned off")
    try:
        patterns = await asyncio.to_thread(
            get_cv_predictor().classify_screenshot, request.screenshot_b64
        )
    except InvalidImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    logger.info("Screenshot analysis complete", patterns=len(patterns), domain=request.domain)
    return ScreenshotAnalysisResponse(data=patterns, status_code=200)


@router.post("/full", response_model=FullAnalysisResponse)
async def analyze_full(
    request: FullAnalysisRequest,
    background_tasks: BackgroundTasks,
) -> FullAnalysisResponse:
    """Run NLP + CV analysis, fuse results, persist to MongoDB, and return ScanResult.

    Args:
        request: FullAnalysisRequest with text, optional screenshot, and domain.
        background_tasks: FastAPI background task queue.

    Returns:
        FullAnalysisResponse with the complete ScanResult.
    """
    try:
        scan = await run_full_scan(request)
    except InvalidImageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    background_tasks.add_task(persist_scan, scan)
    background_tasks.add_task(index_scan, scan)
    return FullAnalysisResponse(data=scan, status_code=200)


# ── RAG endpoint ─────────────────────────────────────────────────────────────

rag_router = APIRouter(prefix="/rag", tags=["RAG"])


@rag_router.get("/ask", dependencies=[Depends(require_admin)])
async def rag_ask(
    q: str = Query(min_length=2, max_length=500),
    top_k: int = Query(default=5, ge=1, le=20),
) -> dict:
    """Find T&C clauses semantically similar to the query (admin only).

    Args:
        q: Natural-language query (e.g., 'What hidden fees exist?').
        top_k: Number of similar clauses to return.

    Returns:
        Standard API response with a list of similar clause evidence passages.
    """
    results = await rag_service.query_similar_clauses(q, top_k=top_k)
    return {"data": results, "error": None, "status_code": 200}
