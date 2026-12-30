"""pytest configuration and shared fixtures."""

import os

# Set before the app is imported, so a developer's .env cannot change the results.
os.environ.update({
    "APP_ENV": "test",
    "ADMIN_API_KEY": "test-admin-key",
    "JWT_SECRET": "test-jwt-secret-that-is-long-enough-for-hs256",
    "ALLOWED_HOSTS": '["test"]',
    "CORS_ORIGINS": '["http://localhost:5173"]',
    # Same inputs everywhere: keyword classifier, no model downloads.
    "NLP_MODEL_PATH": "./no-model",
    "HF_HUB_OFFLINE": "1",
})

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

pytest_plugins = ["pytest_asyncio"]


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    """Give every test a fresh request allowance."""
    from app import security

    security._local_counts.clear()


@pytest.fixture
def admin_headers() -> dict:
    """Headers that authenticate as the admin."""
    return {"X-API-Key": "test-admin-key"}


@pytest.fixture
async def client():
    """Async test client for the FastAPI app."""
    from app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac


@pytest.fixture
def scan_doc() -> dict:
    """A stored scan document."""
    return {
        "scan_id": "test-scan-123",
        "domain": "testbank.com",
        "page_title": "Test Bank Credit Card",
        "risk_score": {"score": 7.5, "nlp_score": 8.0, "cv_score": 6.5, "level": "high"},
        "top_patterns": [],
        "nlp_results": [],
        "cv_results": [],
        "pdf_urls": [],
        "scanned_at": "2026-01-05T10:00:00Z",
    }


@pytest.fixture
def cv_on(monkeypatch):
    """Turn the image model on for one test; it is off by default."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "cv_enabled", True)
