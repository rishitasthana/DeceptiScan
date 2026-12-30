"""Removes personal data from page text before it is stored."""

from __future__ import annotations

import re

from app.models.scan import LabeledClause, ScanResult

_EMAIL = re.compile(r"\b[\w.+-]{1,64}@[\w-]{1,63}(?:\.[\w-]{1,63}){1,4}\b")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")  # Indian tax ID
_LONG_NUMBER = re.compile(r"(?<![\w.,])\+?\d{1,5}(?:[ -]?\d{2,5}){1,5}(?!\w|[.,]\d)")
_MIN_DIGITS = 9


def _mask_number(match: re.Match) -> str:
    """Mask card, account, ID and phone numbers but keep prices and years."""
    text = match.group(0)
    return "[number removed]" if sum(c.isdigit() for c in text) >= _MIN_DIGITS else text


def redact(text: str) -> str:
    """Mask emails, tax IDs and long numbers in a piece of text."""
    text = _EMAIL.sub("[email removed]", text)
    text = _PAN.sub("[ID removed]", text)
    return _LONG_NUMBER.sub(_mask_number, text)


def redact_scan(scan: ScanResult) -> ScanResult:
    """Return a copy of a scan that is safe to store.

    Args:
        scan: The scan as returned to the person who ran it.

    Returns:
        A copy with clause text and title redacted, and URL queries dropped.
    """

    def clean(item):
        """Redact clause text; UI patterns hold no page text."""
        if isinstance(item, LabeledClause):
            return item.model_copy(update={"text": redact(item.text), "evidence": [redact(e) for e in item.evidence]})
        return item

    return scan.model_copy(
        update={
            "page_title": redact(scan.page_title) if scan.page_title else scan.page_title,
            "nlp_results": [clean(c) for c in scan.nlp_results],
            "top_patterns": [clean(p) for p in scan.top_patterns],
            "pdf_urls": [u.split("?", 1)[0].split("#", 1)[0] for u in scan.pdf_urls],
        }
    )
