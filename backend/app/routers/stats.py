"""Statistics router: aggregated figures for the admin dashboard."""

from __future__ import annotations

from datetime import datetime, timedelta, UTC

from fastapi import APIRouter, Depends, Query

from app.database import col_community_reports, col_scan_history
from app.security import require_admin

router = APIRouter(prefix="/stats", tags=["Statistics"], dependencies=[Depends(require_admin)])

_LEVELS = ("low", "medium", "high", "critical")


def _overview_pipeline(since: str) -> list[dict]:
    """Build the aggregation for all scans on or after an ISO date."""
    not_clean = {"$match": {"_id": {"$ne": "clean"}}}
    return [
        {"$match": {"scanned_at": {"$gte": since}}},
        {"$project": {
            "domain": 1, "risk_score": 1, "scan_id": 1,
            "day": {"$substrBytes": ["$scanned_at", 0, 10]},
            "scanned_at": 1,
            # A pattern counts once per scan, however many clauses show it.
            "patterns": {"$setUnion": [
                {"$reduce": {
                    "input": {"$ifNull": ["$nlp_results.labels", []]},
                    "initialValue": [],
                    "in": {"$setUnion": ["$$value", "$$this"]},
                }},
                {"$ifNull": ["$cv_results.label", []]},
            ]},
        }},
        {"$facet": {
            "totals": [
                {"$group": {
                    "_id": None,
                    "scans": {"$sum": 1},
                    "average": {"$avg": "$risk_score.score"},
                    "domains": {"$addToSet": "$domain"},
                }},
                {"$project": {"scans": 1, "average": 1, "domains": {"$size": "$domains"}}},
            ],
            "levels": [{"$group": {"_id": "$risk_score.level", "count": {"$sum": 1}}}],
            "daily": [{"$group": {"_id": "$day", "count": {"$sum": 1}}}],
            "patterns": [
                {"$unwind": "$patterns"},
                {"$group": {"_id": "$patterns", "count": {"$sum": 1}}},
                not_clean,
                {"$sort": {"count": -1, "_id": 1}},
                {"$limit": 8},
            ],
            "alerts": [
                {"$match": {"risk_score.level": {"$in": ["high", "critical"]}}},
                {"$sort": {"scanned_at": -1}},
                {"$limit": 5},
                {"$project": {
                    "_id": 0, "domain": 1, "scan_id": 1, "scanned_at": 1,
                    "score": "$risk_score.score", "level": "$risk_score.level",
                }},
            ],
        }},
    ]


@router.get("/overview")
async def get_overview(days: int = Query(default=7, ge=1, le=90)) -> dict:
    """Return dashboard figures for the last N days, today included.

    Args:
        days: Length of the period.

    Returns:
        Standard API response with totals, the change against the previous
        period, risk levels, daily volume, top patterns and recent alerts.
    """
    today = datetime.now(UTC).date()
    first = today - timedelta(days=days - 1)
    previous = first - timedelta(days=days)

    rows = await col_scan_history().aggregate(_overview_pipeline(first.isoformat())).to_list(length=1)
    facets = rows[0] if rows else {}
    totals = (facets.get("totals") or [{}])[0]
    previous_scans = await col_scan_history().count_documents(
        {"scanned_at": {"$gte": previous.isoformat(), "$lt": first.isoformat()}}
    )
    pending = await col_community_reports().count_documents({"status": "pending"})

    levels = {r["_id"]: r["count"] for r in facets.get("levels", [])}
    daily = {r["_id"]: r["count"] for r in facets.get("daily", [])}
    scans = totals.get("scans", 0)
    average = totals.get("average")
    dates = [(first + timedelta(days=i)).isoformat() for i in range(days)]
    return {
        "data": {
            "days": days,
            "total_scans": scans,
            "unique_domains": totals.get("domains", 0),
            "average_risk": round(average, 1) if average is not None else None,
            # No percentage exists when the previous period had no scans.
            "scan_change_pct": (
                round((scans - previous_scans) / previous_scans * 100, 1) if previous_scans else None
            ),
            "risk_levels": {level: levels.get(level, 0) for level in _LEVELS},
            "daily_scans": [{"date": d, "count": daily.get(d, 0)} for d in dates],
            "top_patterns": [
                {"label": r["_id"], "count": r["count"]} for r in facets.get("patterns", [])
            ],
            "recent_alerts": facets.get("alerts", []),
            "pending_reports": pending,
        },
        "error": None,
        "status_code": 200,
    }
