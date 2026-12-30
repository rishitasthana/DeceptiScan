"""Tests for /report/* endpoints."""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, patch



@pytest.mark.asyncio
async def test_get_pdf_not_found(client):
    """GET /report/pdf/{scan_id} should return 404 for unknown scan_id."""
    with patch("app.routers.report.col_scan_history") as mock_col:
        mock_col.return_value.find_one = AsyncMock(return_value=None)
        response = await client.get("/report/pdf/nonexistent-scan-id")

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_get_metrics_returns_structure(client):
    """GET /report/metrics should return nlp_metrics and cv_metrics dicts."""
    response = await client.get("/report/metrics")
    assert response.status_code == 200
    body = response.json()
    assert body["status_code"] == 200
    assert "nlp_metrics" in body["data"]
    assert "cv_metrics" in body["data"]


@pytest.mark.asyncio
async def test_get_pdf_success(client):
    """GET /report/pdf/{scan_id} should return PDF bytes for a known scan."""
    from datetime import datetime, UTC

    mock_scan_doc = {
        "scan_id": "test-scan-123",
        "domain": "testbank.com",
        "page_title": "Test Bank Credit Card",
        "risk_score": {"score": 7.5, "nlp_score": 8.0, "cv_score": 6.5, "level": "high"},
        "top_patterns": [],
        "nlp_results": [],
        "cv_results": [],
        "pdf_urls": [],
        "scanned_at": datetime.now(UTC).isoformat(),
    }
    fake_pdf = b"%PDF-1.4 fake pdf content"

    with patch("app.routers.report.col_scan_history") as mock_col:
        mock_col.return_value.find_one = AsyncMock(return_value=mock_scan_doc)
        with patch("app.routers.report.generate_pdf_report", new_callable=AsyncMock, return_value=fake_pdf):
            response = await client.get("/report/pdf/test-scan-123")

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"


@pytest.mark.asyncio
async def test_pdf_renders_without_loading_resources(scan_doc):
    """The real PDF engine renders the template (needs WeasyPrint's system libraries)."""
    from app.models.scan import ScanResult
    from app.services.pdf_service import PdfUnavailableError, generate_pdf_report

    scan_doc["nlp_results"] = [{
        "text": "<img src='http://127.0.0.1:1/x.png'> A fee applies.",
        "labels": ["fee_burial"], "severity": 0.9, "recommendation": "Ask for the total cost.",
    }]
    try:
        pdf = await generate_pdf_report(ScanResult(**scan_doc))
    except PdfUnavailableError:
        pytest.skip("WeasyPrint system libraries are not installed")
    assert pdf.startswith(b"%PDF")


def test_pdf_template_counts_flagged_clauses(scan_doc):
    """The heading matches the listed clauses, and an unused image model has no score."""
    from app.models.scan import ScanResult
    from app.services.pdf_service import _jinja_env

    scan_doc["nlp_results"] = [
        {"text": "Only 3 left!", "labels": ["urgency_language"], "severity": 0.4},
        {"text": "Personal loan in Delhi", "labels": ["clean"], "severity": 0},
    ]
    html = _jinja_env.get_template("report.html").render(scan=ScanResult(**scan_doc), now="now")
    assert "1 of 2 clauses flagged" in html
    assert "Only 3 left!" in html and "Personal loan in Delhi" not in html
    assert "screenshot not analysed" in html

    scan_doc["nlp_results"] = scan_doc["nlp_results"][1:]
    html = _jinja_env.get_template("report.html").render(scan=ScanResult(**scan_doc), now="now")
    assert "No dark patterns detected in the text" in html
