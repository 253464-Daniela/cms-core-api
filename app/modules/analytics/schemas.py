from typing import Any
from uuid import UUID

from pydantic import BaseModel


class SiteAnalyticsResponse(BaseModel):
    site_id: UUID
    site_slug: str
    date_from: str | None = None
    date_to: str | None = None
    beacon: dict[str, Any]
    ga4: dict[str, Any]
    gsc: dict[str, Any]
    uptime: dict[str, Any]


class DocumentMetricsResponse(BaseModel):
    document_id: str
    site_id: UUID
    site_slug: str | None = None
    source: str = "beacon"
    provenance: dict[str, Any]
    views_total: int
    unique_visitors: int
    sessions_total: int
    avg_dwell_time_sec: int
    bounce_rate_bp: int
