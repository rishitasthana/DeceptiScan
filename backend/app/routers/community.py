"""Community reports router: POST /community/report and admin management endpoints."""

from __future__ import annotations

from datetime import datetime, UTC
from typing import Annotated, Literal

import structlog
from bson import ObjectId
from bson.errors import InvalidId
from fastapi import APIRouter, Depends, HTTPException, Path, Query

from app.database import col_community_reports
from app.models.community import (
    CommunityReport,
    CommunityReportListResponse,
    CommunityReportRequest,
    CommunityReportResponse,
    ReportStatus,
)
from app.security import rate_limit, require_admin
from app.validators import normalize_domain

router = APIRouter(prefix="/community", tags=["Community"])
logger = structlog.get_logger(__name__)


@router.post(
    "/report",
    response_model=CommunityReportResponse,
    status_code=201,
    dependencies=[Depends(rate_limit("community", "report_rate_per_minute"))],
)
async def submit_report(
    request: CommunityReportRequest,
) -> CommunityReportResponse:
    """Accept a user-submitted dark pattern flag.

    Args:
        request: CommunityReportRequest with domain and description.

    Returns:
        CommunityReportResponse with the created report document.
    """
    report = CommunityReport(
        domain=request.domain,
        pattern_type=request.pattern_type,
        description=request.description,
        url=request.url,
        reporter_id=request.reporter_id,
        status=ReportStatus.pending,
    )
    doc = report.model_dump(mode="json", exclude={"id"})
    result = await col_community_reports().insert_one(doc)
    report.id = str(result.inserted_id)

    logger.info("Community report submitted", domain=request.domain, id=report.id)
    return CommunityReportResponse(data=report, status_code=201)


@router.get("/summary/{domain}")
async def community_summary(domain: Annotated[str, Path(max_length=253)]) -> dict:
    """Return how many approved community reports a domain has, by pattern.

    Only counts are public. Report text stays with the moderators.

    Args:
        domain: Hostname to look up.

    Returns:
        Standard API response with the total and the per-pattern counts.
    """
    try:
        host = normalize_domain(domain)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"domain: {exc}") from exc
    cursor = col_community_reports().aggregate([
        {"$match": {
            "domain": host,
            "status": ReportStatus.approved.value,
            "pattern_type": {"$ne": "false_positive"},
        }},
        {"$group": {"_id": "$pattern_type", "count": {"$sum": 1}}},
        {"$sort": {"count": -1}},
    ])
    rows = await cursor.to_list(length=50)
    patterns = [{"pattern_type": r["_id"], "count": r["count"]} for r in rows]
    return {
        "data": {"domain": host, "total": sum(p["count"] for p in patterns), "patterns": patterns},
        "error": None,
        "status_code": 200,
    }


@router.get(
    "/reports", response_model=CommunityReportListResponse, dependencies=[Depends(require_admin)]
)
async def list_reports(
    status: Literal["pending", "approved", "rejected", "all"] = Query(default="pending"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> CommunityReportListResponse:
    """List community reports filtered by status (admin only).

    Args:
        status: Filter by report status (pending/approved/rejected/all).
        page: Page number.
        page_size: Results per page.

    Returns:
        CommunityReportListResponse with a list of CommunityReport objects.
    """
    skip = (page - 1) * page_size
    query = {"status": status} if status != "all" else {}
    cursor = col_community_reports().find(query, sort=[("created_at", -1)]).skip(skip).limit(page_size)
    docs = await cursor.to_list(length=page_size)
    total = await col_community_reports().count_documents(query)

    reports = [
        CommunityReport(
            id=str(d.get("_id", "")), **{k: v for k, v in d.items() if k not in ("_id", "id")}
        )
        for d in docs
    ]
    return CommunityReportListResponse(data=reports, total=total, status_code=200)


async def _review(report_id: str, new_status: ReportStatus) -> None:
    """Set the moderation status of a report.

    Args:
        report_id: MongoDB ObjectId of the report.
        new_status: Status to store.

    Raises:
        HTTPException: 404 if no such report exists.
    """
    try:
        object_id = ObjectId(report_id)
    except InvalidId as exc:
        raise HTTPException(status_code=404, detail="Report not found") from exc
    result = await col_community_reports().update_one(
        {"_id": object_id},
        {"$set": {"status": new_status.value, "reviewed_at": datetime.now(UTC)}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Report not found")


@router.patch("/report/{report_id}/approve", dependencies=[Depends(require_admin)])
async def approve_report(report_id: str) -> dict:
    """Approve a community report (admin only)."""
    await _review(report_id, ReportStatus.approved)
    return {"data": {"approved": True}, "error": None, "status_code": 200}


@router.patch("/report/{report_id}/reject", dependencies=[Depends(require_admin)])
async def reject_report(report_id: str) -> dict:
    """Reject a community report (admin only)."""
    await _review(report_id, ReportStatus.rejected)
    return {"data": {"rejected": True}, "error": None, "status_code": 200}
