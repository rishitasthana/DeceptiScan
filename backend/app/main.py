"""FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from app.config import get_settings
from app.database import close_db, connect_db
from app.errors import register_error_handlers
from app.middleware import BodySizeLimitMiddleware, SecurityHeadersMiddleware
from app.pinecone_client import init_vector_store
from app.routers.analyze import rag_router, router as analyze_router
from app.routers.auth import router as auth_router
from app.routers.community import router as community_router
from app.routers.products import router as products_router
from app.routers.report import router as report_router
from app.routers.stats import router as stats_router
from app.services.cache_service import close_cache, init_cache

logger = structlog.get_logger(__name__)

API_VERSION = "1.1.0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage application startup and shutdown lifecycle."""
    settings = get_settings()

    # ── Startup ───────────────────────────────────────────────────────────
    logger.info("Starting Dark Pattern Detector API", env=settings.app_env)

    if settings.is_local and settings.admin_api_key == "dev-secret-change-me":
        logger.warning("ADMIN_API_KEY is the published example value — change it in backend/.env")

    await connect_db()
    await init_cache()
    await init_vector_store()

    logger.info("All services initialized — API ready")
    yield

    # ── Shutdown ──────────────────────────────────────────────────────────
    await close_db()
    await close_cache()
    logger.info("API shutdown complete")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    app = FastAPI(
        title="Dark Pattern Detector API",
        description=(
            "Detects manipulative dark patterns in financial product websites "
            "using NLP (Legal-BERT) and computer vision (ResNet-50) models."
        ),
        version=API_VERSION,
        docs_url="/docs" if settings.is_local else None,
        redoc_url="/redoc" if settings.is_local else None,
        openapi_url="/openapi.json" if settings.is_local else None,
        lifespan=lifespan,
    )

    # ── CORS ──────────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        # Browsers send a CORS preflight for the extension's service worker even
        # with host_permissions, so its origin must be accepted. The id of an
        # unpacked extension differs per computer.
        allow_origin_regex=r"chrome-extension://[a-p]{32}",
        # Auth uses headers, never cookies, so credentialed CORS is not needed.
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Content-Type", "Authorization", "X-API-Key"],
    )
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)
    app.add_middleware(SecurityHeadersMiddleware)
    register_error_handlers(app)

    # ── Routers ───────────────────────────────────────────────────────────
    app.include_router(auth_router)
    app.include_router(analyze_router)
    app.include_router(rag_router)
    app.include_router(products_router)
    app.include_router(community_router)
    app.include_router(report_router)
    app.include_router(stats_router)

    @app.get("/health", tags=["Health"])
    async def health_check() -> dict:
        """Return API health status."""
        return {"data": {"status": "ok", "version": API_VERSION}, "error": None, "status_code": 200}

    return app


app = create_app()
