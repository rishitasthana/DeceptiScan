"""Shared input validation helpers."""

from __future__ import annotations

import re
from urllib.parse import urlsplit

_HOST_RE = re.compile(r"[a-z0-9_\[\]:]([a-z0-9._:\[\]-]*[a-z0-9\]])?")


def normalize_domain(value: str) -> str:
    """Lowercase a hostname and reject anything that is not one.

    Args:
        value: Hostname as reported by the browser.

    Returns:
        The normalized hostname.

    Raises:
        ValueError: If the value contains characters a hostname cannot have.
    """
    host = value.strip().rstrip(".").lower()
    if len(host) > 253 or not _HOST_RE.fullmatch(host):
        raise ValueError("must be a valid hostname")
    return host


def http_url(value: str) -> bool:
    """Return True if the value is an absolute http(s) URL of sane length."""
    if len(value) > 2048:
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)
