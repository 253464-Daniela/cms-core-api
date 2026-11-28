from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.modules.analytics.adapters import (
    HttpxUptimeProbeAdapter,
    SqlAlchemyAnalyticsRepository,
)
from app.modules.analytics.metrics_proxy import HttpxMetricsClient
from app.modules.analytics.ports import (
    GoogleAnalyticsPort,
    MetricsClientPort,
    SearchConsolePort,
    UptimeProbePort,
)
from app.modules.analytics.schemas import (
    DocumentMetricsResponse,
    SiteAnalyticsResponse,
)
from app.modules.analytics.service import AnalyticsService
from app.modules.integrations.google_metrics import (
    GoogleAnalyticsAdapter,
    SearchConsoleAdapter,
)
from app.modules.integrations.google_oauth import GoogleOAuthClient
from app.modules.integrations.ports import GoogleOAuthPort

router = APIRouter(tags=["analytics"])


def get_metrics_client(
    settings: Settings = Depends(get_settings),
) -> MetricsClientPort:
    return HttpxMetricsClient(settings)


def get_ga4_adapter() -> GoogleAnalyticsPort:
    return GoogleAnalyticsAdapter()


def get_gsc_adapter() -> SearchConsolePort:
    return SearchConsoleAdapter()


def get_uptime_probe() -> UptimeProbePort:
    return HttpxUptimeProbeAdapter()


def get_analytics_google_oauth(
    settings: Settings = Depends(get_settings),
) -> GoogleOAuthPort:
    return GoogleOAuthClient(settings)


def get_analytics_service(
    db: AsyncSession = Depends(get_db),
    metrics_client: MetricsClientPort = Depends(get_metrics_client),
    ga4_adapter: GoogleAnalyticsPort = Depends(get_ga4_adapter),
    gsc_adapter: SearchConsolePort = Depends(get_gsc_adapter),
    uptime_probe: UptimeProbePort = Depends(get_uptime_probe),
    google_oauth: GoogleOAuthPort = Depends(get_analytics_google_oauth),
) -> AnalyticsService:
    return AnalyticsService(
        SqlAlchemyAnalyticsRepository(db),
        metrics_client=metrics_client,
        ga4_adapter=ga4_adapter,
        gsc_adapter=gsc_adapter,
        uptime_probe=uptime_probe,
        google_oauth=google_oauth,
    )


@router.get("/sites/{site_id}/analytics", response_model=SiteAnalyticsResponse)
async def get_site_analytics(
    site_id: UUID,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    service: AnalyticsService = Depends(get_analytics_service),
    _user: User = Depends(get_current_user),
) -> SiteAnalyticsResponse:
    return await service.get_site_analytics(
        site_id, date_from=date_from, date_to=date_to
    )


@router.get("/documents/{document_id}/metrics", response_model=DocumentMetricsResponse)
async def get_document_metrics(
    document_id: UUID,
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    service: AnalyticsService = Depends(get_analytics_service),
    _user: User = Depends(get_current_user),
) -> DocumentMetricsResponse:
    return await service.get_document_metrics(
        document_id, date_from=date_from, date_to=date_to
    )
