"""Admin authentication and per-client rate limiting."""

from __future__ import annotations

import hmac
import time
from collections.abc import Awaitable, Callable

from fastapi import Header, HTTPException, Request

from app.config import get_settings
from app.services import cache_service

_WINDOW_SECONDS = 60
_MAX_TRACKED = 10_000
_ADMIN_FAILURES_PER_MINUTE = 10

_local_counts: dict[str, int] = {}


def _client(request: Request) -> str:
    """Return the peer address. Forwarded headers are left to the ASGI server."""
    return request.client.host if request.client else "unknown"


def _local_incr(key: str, window: int) -> int:
    """Count a hit in process memory, for when Redis is unavailable."""
    if len(_local_counts) >= _MAX_TRACKED:
        for stale in [k for k in _local_counts if not k.endswith(f":{window}")]:
            del _local_counts[stale]
        if len(_local_counts) >= _MAX_TRACKED:
            _local_counts.clear()
    _local_counts[key] = _local_counts.get(key, 0) + 1
    return _local_counts[key]


async def _hit(bucket: str, request: Request, limit: int) -> None:
    """Record one request and raise 429 once the client is over the limit."""
    now = time.time()
    window = int(now // _WINDOW_SECONDS)
    key = f"rate:{bucket}:{_client(request)}:{window}"
    count = await cache_service.incr_window(key, _WINDOW_SECONDS)
    if count is None:
        count = _local_incr(key, window)
    if count > limit:
        retry_after = max(1, int((window + 1) * _WINDOW_SECONDS - now))
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )


def rate_limit(bucket: str, setting: str) -> Callable[[Request], Awaitable[None]]:
    """Create a dependency that limits requests per client per minute.

    Args:
        bucket: Name that groups endpoints sharing one allowance.
        setting: Name of the Settings field holding the limit.

    Returns:
        A FastAPI dependency.
    """

    async def dependency(request: Request) -> None:
        """Enforce the limit for the current request."""
        await _hit(bucket, request, getattr(get_settings(), setting))

    return dependency


async def require_admin(request: Request, x_api_key: str = Header(default="")) -> None:
    """Validate the admin API key header.

    Args:
        request: The incoming request.
        x_api_key: Value of the X-API-Key header.

    Raises:
        HTTPException: 503 if no key is configured, 403 if the key is wrong,
            429 after repeated wrong keys.
    """
    expected = get_settings().admin_api_key
    if not expected:
        raise HTTPException(status_code=503, detail="ADMIN_API_KEY is not configured on the server")
    if not hmac.compare_digest(x_api_key.encode(), expected.encode()):
        await _hit("admin-failure", request, _ADMIN_FAILURES_PER_MINUTE)
        raise HTTPException(status_code=403, detail="Invalid admin API key")
