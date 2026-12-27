"""Exception handlers that keep the { data, error, status_code } response shape."""

from __future__ import annotations

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = structlog.get_logger(__name__)


def _body(message: str, status_code: int, headers: dict | None = None) -> JSONResponse:
    """Build a standard error response."""
    return JSONResponse(
        {"data": None, "error": message, "status_code": status_code},
        status_code=status_code,
        headers=headers,
    )


def register_error_handlers(app: FastAPI) -> None:
    """Attach handlers for HTTP, validation and unexpected errors."""

    @app.exception_handler(StarletteHTTPException)
    async def on_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        """Return deliberate HTTP errors in the standard shape."""
        return _body(str(exc.detail), exc.status_code, getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def on_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        """Name the invalid fields without echoing the submitted values."""
        problems = [
            f"{'.'.join(str(part) for part in err['loc'][1:]) or 'body'}: {err['msg']}"
            for err in exc.errors()[:5]
        ]
        return _body("; ".join(problems) or "Invalid request", 422)

    @app.exception_handler(Exception)
    async def on_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        """Log the details and return none of them to the client."""
        logger.error("Unhandled error", path=request.url.path, error=repr(exc))
        return _body("Internal server error", 500)
