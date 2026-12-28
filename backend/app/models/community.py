"""Pydantic v2 schemas for community reports / flagging."""

from __future__ import annotations

from datetime import datetime, UTC
from enum import Enum
from typing import Annotated, Optional

from pydantic import AfterValidator, BaseModel, Field, field_validator

from app.validators import http_url, normalize_domain


class ReportStatus(str, Enum):
    """Lifecycle status of a community report."""

    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class CommunityReportRequest(BaseModel):
    """Request body for POST /community/report."""

    domain: Annotated[str, AfterValidator(normalize_domain)] = Field(
        ..., max_length=253, description="Domain being reported"
    )
    pattern_type: str = Field(
        ..., pattern=r"^[a-z][a-z_]{1,63}$", description="Type of dark pattern observed"
    )
    description: str = Field(..., min_length=10, max_length=2000, description="User description")
    url: Optional[str] = Field(None, max_length=2048, description="Specific URL observed")
    reporter_id: Optional[str] = Field(None, max_length=64, description="Anonymous user ID")

    @field_validator("url")
    @classmethod
    def _check_url(cls, value: Optional[str]) -> Optional[str]:
        """Accept only http(s) links, because moderators open them."""
        if value is not None and not http_url(value):
            raise ValueError("must be an http or https URL")
        return value


class CommunityReport(BaseModel):
    """Full community report document stored in MongoDB."""

    id: Optional[str] = None
    domain: str
    pattern_type: str
    description: str
    url: Optional[str] = None
    reporter_id: Optional[str] = None
    status: ReportStatus = ReportStatus.pending
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    reviewed_at: Optional[datetime] = None
    reviewer_note: Optional[str] = None


class CommunityReportResponse(BaseModel):
    """Response for POST /community/report."""

    data: Optional[CommunityReport] = None
    error: Optional[str] = None
    status_code: int = 201


class CommunityReportListResponse(BaseModel):
    """Response for GET /community/reports (admin)."""

    data: list[CommunityReport] = Field(default_factory=list)
    total: int = 0
    error: Optional[str] = None
    status_code: int = 200
