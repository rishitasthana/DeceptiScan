"""Products router: scanned domains, their history, and CSV export (admin only)."""

from __future__ import annotations

import csv
import io
import re
from typing import List

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.database import col_scan_history
from app.models.product import ProductListResponse, ProductScanHistoryResponse, ProductSummary
from app.security import require_admin

# Scans hold the text of pages people visited, so none of this is public.
router = APIRouter(prefix="/products", tags=["Products"], dependencies=[Depends(require_admin)])
logger = structlog.get_logger(__name__)

_EXPORT_LIMIT = 10_000
_LATEST_PER_DOMAIN = [
    {"$sort": {"scanned_at": -1}},
    {
        "$group": {
            "_id": "$domain",
            "last_risk_score": {"$first": "$risk_score.score"},
            "risk_level": {"$first": "$risk_score.level"},
            "scan_count": {"$sum": 1},
            "last_scanned_at": {"$first": "$scanned_at"},
            "scan_id": {"$first": "$scan_id"},
        }
    },
]


def _summaries(docs: List[dict]) -> List[ProductSummary]:
    """Convert grouped scan documents into ProductSummary objects."""
    return [
        ProductSummary(
            domain=d["_id"],
            last_risk_score=d.get("last_risk_score", 1.0),
            risk_level=d.get("risk_level", "low"),
            scan_count=d.get("scan_count", 0),
            last_scanned_at=d["last_scanned_at"],
            scan_id=d.get("scan_id"),
        )
        for d in docs
    ]


@router.get("", response_model=ProductListResponse)
async def list_products(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    q: str = Query(default="", max_length=253),
) -> ProductListResponse:
    """Return a paginated list of scanned domains, riskiest first.

    Args:
        page: Page number (1-indexed).
        page_size: Number of results per page.
        q: Optional text the domain must contain.

    Returns:
        ProductListResponse with a list of ProductSummary objects.
    """
    # Escaped, so the search text is never interpreted as a pattern.
    match = [{"$match": {"domain": {"$regex": re.escape(q.strip().lower())}}}] if q.strip() else []
    cursor = col_scan_history().aggregate([
        *match,
        *_LATEST_PER_DOMAIN,
        {"$sort": {"last_risk_score": -1, "_id": 1}},
        {"$skip": (page - 1) * page_size},
        {"$limit": page_size},
    ])
    docs = await cursor.to_list(length=page_size)
    total_cursor = col_scan_history().aggregate([
        *match,
        {"$group": {"_id": "$domain"}},
        {"$count": "total"},
    ])
    total_docs = await total_cursor.to_list(length=1)
    total = total_docs[0]["total"] if total_docs else 0
    return ProductListResponse(data=_summaries(docs), total=total, status_code=200)


@router.get("/history", response_model=ProductListResponse)
async def get_recent_history(
    limit: int = Query(default=10, ge=1, le=100),
) -> ProductListResponse:
    """Return the most recently scanned domains sorted by scan time.

    Args:
        limit: Maximum number of entries to return.

    Returns:
        ProductListResponse with the most recent domain summaries.
    """
    cursor = col_scan_history().aggregate([
        *_LATEST_PER_DOMAIN,
        {"$sort": {"last_scanned_at": -1}},
        {"$limit": limit},
    ])
    docs = await cursor.to_list(length=limit)
    return ProductListResponse(data=_summaries(docs), total=len(docs), status_code=200)


def _csv_cell(value: object) -> object:
    """Stop spreadsheet programs from running text cells as formulas."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


@router.get("/export.csv", response_class=Response)
async def export_scans() -> Response:
    """Download the most recent scans as a CSV file, one row per scan.

    Returns:
        CSV file with at most 10,000 rows, newest first.
    """
    cursor = col_scan_history().find(
        {},
        {
            "_id": 0, "scan_id": 1, "domain": 1, "page_title": 1, "scanned_at": 1,
            "risk_score": 1, "nlp_results.labels": 1, "cv_results.label": 1,
        },
        sort=[("scanned_at", -1)],
    ).limit(_EXPORT_LIMIT)
    docs = await cursor.to_list(length=_EXPORT_LIMIT)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["scanned_at", "domain", "page_title", "risk_score", "risk_level", "patterns", "scan_id"]
    )
    for doc in docs:
        labels = {lbl for c in doc.get("nlp_results", []) for lbl in c.get("labels", [])}
        labels |= {p.get("label") for p in doc.get("cv_results", [])}
        risk = doc.get("risk_score", {})
        row = [
            doc.get("scanned_at"), doc.get("domain"), doc.get("page_title") or "",
            risk.get("score"), risk.get("level"),
            "; ".join(sorted(lbl for lbl in labels if lbl and lbl != "clean")),
            doc.get("scan_id"),
        ]
        writer.writerow([_csv_cell(cell) for cell in row])

    return Response(
        content="\ufeff" + buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="deceptiscan-scans.csv"'},
    )


@router.get("/{domain}", response_model=ProductScanHistoryResponse)
async def get_product_scans(
    domain: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ProductScanHistoryResponse:
    """Return paginated scan history for a specific domain.

    Args:
        domain: The hostname to look up (e.g., 'chase.com').
        page: Page number (1-indexed).
        page_size: Results per page.

    Returns:
        ProductScanHistoryResponse with the list of scan documents.
    """
    skip = (page - 1) * page_size
    cursor = col_scan_history().find(
        {"domain": domain},
        {"_id": 0},
        sort=[("scanned_at", -1)],
    ).skip(skip).limit(page_size)

    docs = await cursor.to_list(length=page_size)
    total = await col_scan_history().count_documents({"domain": domain})

    if not docs and page == 1:
        raise HTTPException(status_code=404, detail="No scans found for this domain")

    return ProductScanHistoryResponse(
        data=docs,
        total=total,
        page=page,
        page_size=page_size,
        status_code=200,
    )
