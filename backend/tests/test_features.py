"""Tests for text rules, scoring, statistics and community summaries."""

from __future__ import annotations

from datetime import datetime, UTC
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.scan import CVLabel, LabeledClause, NLPLabel, UIPattern
from app.services.fusion_service import fuse_results
from app.services.nlp_service import _LABELS, NLPPredictor, _label_clause
from app.services.pattern_rules import match_rules


@pytest.mark.parametrize("text,label", [
    ("No thanks, I don't want to save money.", "confirmshaming"),
    ("No thanks, I prefer paying full price", "confirmshaming"),
    ("Any dispute shall be resolved by binding arbitration.", "forced_arbitration"),
    ("You waive your right to participate in a class action lawsuit.", "forced_arbitration"),
    ("We may change these terms at any time without notice.", "unilateral_changes"),
    ("The bank reserves the right to modify the interest rate at its sole discretion.", "unilateral_changes"),
    ("We may share your personal information with third parties.", "third_party_sharing"),
])
def test_rules_match(text, label):
    """Each rule finds typical wording."""
    assert label in match_rules(text)


@pytest.mark.parametrize("text", [
    "We will never share your personal data with third parties.",
    "You may change your address at any branch.",
    "Thanks, I would like to open an account.",
    "The interest rate is fixed for 36 months.",
])
def test_rules_ignore_fair_text(text):
    """Harmless and reassuring sentences are left alone."""
    assert match_rules(text) == {}


def test_model_label_order_is_unchanged():
    """Rule labels must not shift the outputs of the trained six-label model."""
    assert _LABELS == [
        "fee_burial", "auto_renewal_trap", "urgency_language",
        "ambiguous_opt_out", "misleading_free", "clean",
    ]


def test_rule_overrides_clean_and_adds_advice():
    """A clause the model calls clean still shows a rule match."""
    clause = _label_clause("Disputes go to binding arbitration.", {"clean": 0.99})
    assert clause.labels == [NLPLabel.forced_arbitration]
    assert clause.severity > 0
    assert clause.recommendation


def test_repeated_clauses_are_classified_once():
    """Nested page elements repeat text, which must not inflate the results."""
    predictor = NLPPredictor()
    with patch.object(predictor, "_try_load", return_value=False):
        results = predictor.classify_clauses("Our late fee is charged monthly.\n" * 5)
    assert len(results) == 1


def test_missing_screenshot_does_not_lower_the_score():
    """Text-only scans use the text score alone."""
    clauses = [LabeledClause(text="x", labels=[NLPLabel.fee_burial], severity=0.8)]
    assert fuse_results(clauses, []).score == 8.0
    clean = [UIPattern(label=CVLabel.clean, confidence=0.9, severity=0, description="")]
    assert fuse_results(clauses, clean).score < 8.0


async def test_overview_fills_gaps(client, admin_headers):
    """Days without scans are zero and the change is computed."""
    today = datetime.now(UTC).date().isoformat()
    facets = {
        "totals": [{"scans": 6, "average": 5.04, "domains": 2}],
        "levels": [{"_id": "high", "count": 6}],
        "daily": [{"_id": today, "count": 6}],
        "patterns": [{"_id": "fee_burial", "count": 4}],
        "alerts": [],
    }
    with patch("app.routers.stats.col_scan_history") as scans, \
            patch("app.routers.stats.col_community_reports") as reports:
        scans.return_value.aggregate.return_value = MagicMock(to_list=AsyncMock(return_value=[facets]))
        scans.return_value.count_documents = AsyncMock(return_value=4)
        reports.return_value.count_documents = AsyncMock(return_value=3)
        response = await client.get("/stats/overview?days=7", headers=admin_headers)
    data = response.json()["data"]
    assert data["scan_change_pct"] == 50.0
    assert data["average_risk"] == 5.0
    assert [d["count"] for d in data["daily_scans"]] == [0] * 6 + [6]
    assert data["risk_levels"] == {"low": 0, "medium": 0, "high": 6, "critical": 0}
    assert data["pending_reports"] == 3


async def test_overview_without_scans(client, admin_headers):
    """An empty database gives empty figures, not invented ones."""
    with patch("app.routers.stats.col_scan_history") as scans, \
            patch("app.routers.stats.col_community_reports") as reports:
        scans.return_value.aggregate.return_value = MagicMock(to_list=AsyncMock(return_value=[{"totals": []}]))
        scans.return_value.count_documents = AsyncMock(return_value=0)
        reports.return_value.count_documents = AsyncMock(return_value=0)
        response = await client.get("/stats/overview", headers=admin_headers)
    data = response.json()["data"]
    assert data["total_scans"] == 0
    assert data["average_risk"] is None and data["scan_change_pct"] is None


async def test_community_summary_is_public(client):
    """Anyone can see the counts of approved reports."""
    rows = [{"_id": "fee_burial", "count": 3}, {"_id": "urgency_language", "count": 1}]
    with patch("app.routers.community.col_community_reports") as col:
        col.return_value.aggregate.return_value = MagicMock(to_list=AsyncMock(return_value=rows))
        response = await client.get("/community/summary/BadBank.com")
        match = col.return_value.aggregate.call_args.args[0][0]["$match"]
    assert response.json()["data"]["total"] == 4
    assert match["domain"] == "badbank.com" and match["status"] == "approved"


def test_celery_task_stores_the_scan():
    """The background task connects, scans, stores and disconnects."""
    from app.tasks import scan_tasks

    with patch.object(scan_tasks, "connect_db", AsyncMock()) as connect, \
            patch.object(scan_tasks, "close_db", AsyncMock()) as close, \
            patch.object(scan_tasks, "persist_scan", AsyncMock()) as persist:
        result = scan_tasks.async_full_scan.run("bank.com", "A late fee is charged every single month.")
    persist.assert_awaited_once()
    connect.assert_awaited_once()
    close.assert_awaited_once()
    assert result["scan_id"]


def _screenshot() -> str:
    """Create a noisy base64 PNG that the image model reacts to."""
    import base64
    import io
    import os

    from PIL import Image

    buf = io.BytesIO()
    Image.frombytes("RGB", (64, 64), os.urandom(64 * 64 * 3)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


async def test_image_model_is_off_by_default(client):
    """A screenshot changes nothing in a scan while the image model is off."""
    page = {"text": "A processing fee applies to every payment you make.", "domain": "a.com"}
    plain = (await client.post("/analyze/full", json=page)).json()["data"]
    shot = (await client.post(
        "/analyze/full", json={**page, "screenshot_b64": _screenshot()}
    )).json()["data"]
    assert shot["cv_results"] == []
    assert shot["risk_score"] == plain["risk_score"]

    direct = await client.post("/analyze/screenshot", json={"screenshot_b64": _screenshot()})
    assert direct.status_code == 503


async def test_image_model_can_be_turned_on(client, cv_on):
    """With the setting on, a screenshot is analysed as part of the scan."""
    page = {"text": "A processing fee applies to every payment you make.", "domain": "a.com"}
    body = (await client.post(
        "/analyze/full", json={**page, "screenshot_b64": _screenshot()}
    )).json()["data"]
    assert body["cv_results"]


def test_report_says_when_the_screenshot_was_not_analysed(scan_doc):
    """A report must not claim an unchecked screenshot was free of patterns."""
    from app.models.scan import ScanResult
    from app.routers.report import _build_html_report

    html = _build_html_report(ScanResult(**{**scan_doc, "cv_results": []}))
    assert "The screenshot was not analysed" in html
    assert "No dark UI patterns detected in the screenshot" not in html
