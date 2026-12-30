"""Regression tests for the security fixes."""

from __future__ import annotations

import base64
import io
from unittest.mock import AsyncMock, MagicMock, patch

import jwt
import pytest
from fastapi import HTTPException
from PIL import Image

from app.config import Settings, get_settings
from app.models.scan import LabeledClause, NLPLabel, ScanResult

XSS = "<script>alert(1)</script>"


# ── Secrets ───────────────────────────────────────────────────────────────────

def _settings(**values) -> Settings:
    """Build settings without reading a .env file."""
    return Settings(_env_file=None, **values)


@pytest.mark.parametrize("bad", [
    {"jwt_secret": "super-secret-key-change-me", "admin_api_key": "a" * 32},
    {"jwt_secret": "short", "admin_api_key": "a" * 32},
    {"jwt_secret": "j" * 40, "admin_api_key": "dev-secret-change-me"},
    {"jwt_secret": "j" * 40, "admin_api_key": ""},
])
def test_production_refuses_weak_secrets(bad):
    """A deployed server must not start with published or short secrets."""
    with pytest.raises(ValueError):
        _settings(app_env="production", **bad)


def test_production_accepts_strong_secrets():
    """Private, long secrets are accepted."""
    assert _settings(app_env="production", jwt_secret="j" * 40, admin_api_key="a" * 32)


def test_local_default_jwt_secret_is_replaced():
    """The published JWT secret is never used to sign, even locally."""
    settings = _settings(app_env="development", jwt_secret="super-secret-key-change-me")
    assert settings.jwt_secret != "super-secret-key-change-me"


# ── Access control ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", [
    "/products", "/products/history", "/products/export.csv", "/products/bank.com",
    "/rag/ask?q=fees", "/community/reports", "/stats/overview",
])
async def test_admin_endpoints_need_the_key(client, path):
    """Endpoints that expose other people's scans reject missing and wrong keys."""
    assert (await client.get(path)).status_code == 403
    assert (await client.get(path, headers={"X-API-Key": "wrong"})).status_code == 403


async def test_empty_admin_key_never_matches(client, monkeypatch):
    """With no key configured, sending no key must not grant access."""
    monkeypatch.setattr(get_settings(), "admin_api_key", "")
    assert (await client.get("/products")).status_code == 503


async def test_admin_key_guessing_is_limited(client):
    """Repeated wrong keys are answered with 429."""
    codes = [(await client.get("/products", headers={"X-API-Key": "x"})).status_code for _ in range(12)]
    assert codes[0] == 403 and codes[-1] == 429


async def test_token_rules():
    """Forged, unsigned and incomplete tokens are rejected."""
    from app.routers.auth import create_access_token, verify_token

    secret = get_settings().jwt_secret
    assert (await verify_token(create_access_token("a@example.com")))["sub"] == "a@example.com"
    claims = {"sub": "a@example.com", "exp": 9999999999}
    for bad in [
        jwt.encode(claims, "another-secret-that-is-long-enough-123", algorithm="HS256"),
        jwt.encode(claims, "", algorithm="none"),
        jwt.encode({"sub": "a@example.com"}, secret, algorithm="HS256"),
        jwt.encode({**claims, "exp": 1}, secret, algorithm="HS256"),
    ]:
        with pytest.raises(HTTPException) as err:
            await verify_token(bad)
        assert err.value.status_code == 401


async def test_login_rate_limit(client):
    """Password guessing is slowed down."""
    with patch("app.routers.auth.col_users") as col, \
            patch("app.routers.auth.verify_password", return_value=False):
        col.return_value.find_one = AsyncMock(return_value=None)
        payload = {"email": "a@example.com", "password": "x"}
        codes = [(await client.post("/auth/login", json=payload)).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


def test_passlib_hashes_still_verify():
    """Accounts created before the passlib removal can still sign in."""
    from app.routers.auth import verify_password

    # Created with passlib 1.7.4 and bcrypt 4.1.3 for the password "mypassword".
    legacy = "$2b$12$UB6cxl9nrjGorzpQERKN1.1R6j1nmqUxfJYvOFx4trrPi3THsd8fa"
    assert verify_password("mypassword", legacy)
    assert not verify_password("other", legacy)


# ── Injection ─────────────────────────────────────────────────────────────────

async def test_html_report_escapes_page_content(client, scan_doc):
    """Text taken from a scanned page cannot run in the report."""
    scan_doc.update(
        domain=XSS, page_title=XSS,
        nlp_results=[{"text": XSS, "labels": ["fee_burial"], "severity": 0.9,
                      "explanation": XSS, "recommendation": XSS}],
        cv_results=[{"label": "hidden_unsubscribe", "confidence": 0.9, "severity": 0.8,
                     "description": XSS}],
    )
    with patch("app.routers.report.col_scan_history") as col:
        col.return_value.find_one = AsyncMock(return_value=scan_doc)
        response = await client.get("/report/html/test-scan-123")
    assert response.status_code == 200
    assert "<script" not in response.text
    assert "&lt;script&gt;" in response.text
    assert "default-src 'none'" in response.headers["content-security-policy"]


async def test_html_report_omits_clean_clauses(client, scan_doc):
    """Clean clauses are not listed as patterns."""
    scan_doc["nlp_results"] = [{"text": "A harmless sentence here.", "labels": ["clean"]}]
    with patch("app.routers.report.col_scan_history") as col:
        col.return_value.find_one = AsyncMock(return_value=scan_doc)
        response = await client.get("/report/html/test-scan-123")
    assert "harmless" not in response.text


async def test_csv_export_neutralises_formulas(client, admin_headers, scan_doc):
    """A page title cannot become a spreadsheet formula."""
    scan_doc["page_title"] = '=HYPERLINK("http://evil","x")'
    scan_doc["nlp_results"] = [{"labels": ["fee_burial", "clean"]}]
    cursor = MagicMock(to_list=AsyncMock(return_value=[scan_doc]))
    with patch("app.routers.products.col_scan_history") as col:
        col.return_value.find.return_value.limit.return_value = cursor
        response = await client.get("/products/export.csv", headers=admin_headers)
    assert response.status_code == 200
    assert "'=HYPERLINK" in response.text
    assert ",fee_burial," in response.text


async def test_domain_search_is_literal(client, admin_headers):
    """Search text is escaped before it reaches a MongoDB regex."""
    with patch("app.routers.products.col_scan_history") as col:
        col.return_value.aggregate.return_value = MagicMock(to_list=AsyncMock(return_value=[]))
        await client.get("/products", params={"q": "(a+)+.com"}, headers=admin_headers)
        pipeline = col.return_value.aggregate.call_args_list[0].args[0]
    assert pipeline[0]["$match"]["domain"]["$regex"] == r"\(a\+\)\+\.com"


@pytest.mark.parametrize("change", [
    {"domain": "<img src=x onerror=alert(1)>"},
    {"url": "javascript:alert(1)"},
    {"pattern_type": "<b>x</b>"},
    {"description": "x" * 2001},
])
async def test_community_report_rejects_bad_fields(client, change):
    """Report fields shown to moderators are validated."""
    payload = {"domain": "bank.com", "pattern_type": "fee_burial", "description": "Hidden fee in terms"}
    response = await client.post("/community/report", json={**payload, **change})
    assert response.status_code == 422
    assert set(response.json()) == {"data", "error", "status_code"}


async def test_invalid_report_id_is_404(client, admin_headers):
    """A malformed ObjectId is a client error, not a server error."""
    response = await client.patch("/community/report/not-an-id/approve", headers=admin_headers)
    assert response.status_code == 404


def test_local_storage_stays_in_its_directory(tmp_path, monkeypatch):
    """Storage keys cannot climb out of the storage directory."""
    from app import s3_client

    monkeypatch.setattr(get_settings(), "local_storage_dir", str(tmp_path / "store"))
    assert s3_client._resolve_local(tmp_path / "store" / "a.png")
    with pytest.raises(ValueError):
        s3_client._resolve_local(tmp_path / "store" / ".." / "secret.txt")


# ── Resource limits ───────────────────────────────────────────────────────────

async def test_oversized_body_is_rejected(client):
    """Both declared and streamed bodies above the limit get 413."""
    limit = get_settings().max_body_bytes
    declared = await client.post("/analyze/text", content=b"x" * (limit + 1))
    assert declared.status_code == 413

    async def chunks():
        """Send the body without a Content-Length header."""
        for _ in range(limit // 1_000_000 + 2):
            yield b"x" * 1_000_000

    streamed = await client.post(
        "/analyze/text", content=chunks(), headers={"Content-Type": "application/json"}
    )
    assert streamed.status_code == 413


def _png(width: int, height: int) -> str:
    """Create a base64 PNG."""
    buf = io.BytesIO()
    Image.new("1", (width, height)).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


@pytest.mark.parametrize("image", ["not base64!", base64.b64encode(b"hello").decode(), _png(9000, 9000)])
async def test_bad_screenshots_are_client_errors(client, image, cv_on):
    """Garbage and decompression bombs are refused before decoding pixels."""
    response = await client.post("/analyze/screenshot", json={"screenshot_b64": image})
    assert response.status_code == 400


async def test_internal_errors_are_not_disclosed():
    """Unexpected errors reach the client without their message."""
    from httpx import ASGITransport, AsyncClient

    from app.main import app

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        with patch("app.routers.report.col_scan_history", side_effect=RuntimeError("mongodb://user:pw@host")):
            response = await ac.get("/report/html/x")
    assert response.status_code == 500
    assert response.json()["error"] == "Internal server error"


async def test_headers_cors_and_hosts(client):
    """Security headers are present; unknown origins and hosts get nothing."""
    ok = await client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert ok.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert ok.headers["x-content-type-options"] == "nosniff"
    other = await client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers
    assert (await client.get("/health", headers={"Host": "evil.example"})).status_code == 400


# ── Privacy ───────────────────────────────────────────────────────────────────

def test_stored_scans_are_redacted():
    """Personal data is masked, while prices and years survive."""
    from app.services.privacy_service import redact, redact_scan

    text = redact(
        "Mail jo.doe@example.com, card 4111 1111 1111 1111, account 123456789012, "
        "PAN ABCDE1234F, call +91 98765 43210. Fee Rs. 1,00,000.50 or $4,999.00 in 2024-2025 for 36 months."
    )
    for secret in ("jo.doe", "4111", "123456789012", "ABCDE1234F", "98765"):
        assert secret not in text
    for kept in ("1,00,000.50", "$4,999.00", "2024-2025", "36 months"):
        assert kept in text

    clause = LabeledClause(text="Write to a@b.com now", labels=[NLPLabel.fee_burial])
    scan = ScanResult(
        scan_id="s", domain="bank.com", pdf_urls=["https://bank.com/t.pdf?token=abc"],
        risk_score={"score": 5, "nlp_score": 5, "cv_score": 1, "level": "medium"},
        nlp_results=[clause], top_patterns=[clause],
    )
    stored = redact_scan(scan)
    assert "a@b.com" not in stored.model_dump_json()
    assert stored.pdf_urls == ["https://bank.com/t.pdf"]
    assert scan.nlp_results[0].text == "Write to a@b.com now"


async def test_extension_origin_passes_the_scan_preflight(client):
    """The browser preflights the extension's scan request, so it must be allowed."""
    headers = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
    extension = "chrome-extension://" + "abcdefghijklmnop" * 2

    ok = await client.options("/analyze/full", headers={"Origin": extension, **headers})
    assert ok.status_code == 200
    assert ok.headers["access-control-allow-origin"] == extension

    for origin in ("https://evil.example", extension + ".evil.example", "https://" + extension):
        refused = await client.options("/analyze/full", headers={"Origin": origin, **headers})
        assert refused.status_code == 400
        assert "access-control-allow-origin" not in refused.headers
