"""PDF report generation service using Jinja2 + WeasyPrint."""

from __future__ import annotations

import asyncio
from datetime import datetime, UTC

import structlog
from jinja2 import Environment, PackageLoader, select_autoescape

from app.models.scan import ScanResult

logger = structlog.get_logger(__name__)

_jinja_env = Environment(
    loader=PackageLoader("app", "templates"),
    autoescape=select_autoescape(["html"]),
)


class PdfUnavailableError(RuntimeError):
    """The PDF engine or its system libraries are not installed."""


def _deny_fetch(url: str, *_args, **_kwargs):
    """Refuse every URL. The report is self-contained, so nothing may be loaded."""
    raise ValueError("External resources are disabled in reports")


def _render(scan: ScanResult) -> bytes:
    """Render the template and convert it to PDF. Blocking."""
    try:
        from weasyprint import HTML
    except (ImportError, OSError) as exc:
        logger.error("WeasyPrint unavailable", error=str(exc))
        raise PdfUnavailableError(
            "PDF export is not available on this server. Use the HTML report and print it."
        ) from exc

    html_content = _jinja_env.get_template("report.html").render(
        scan=scan, now=datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    )
    return HTML(string=html_content, url_fetcher=_deny_fetch).write_pdf()


async def generate_pdf_report(scan: ScanResult) -> bytes:
    """Render a scan result as a PDF report.

    Args:
        scan: ScanResult document retrieved from MongoDB.

    Returns:
        Raw PDF bytes.

    Raises:
        PdfUnavailableError: If WeasyPrint cannot be loaded.
    """
    pdf_bytes = await asyncio.to_thread(_render, scan)
    logger.info("PDF generated", scan_id=scan.scan_id, bytes=len(pdf_bytes))
    return pdf_bytes
