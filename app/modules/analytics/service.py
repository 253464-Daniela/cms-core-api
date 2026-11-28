import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException

from app.core.crypto import decrypt_secret, encrypt_secret
from app.db.models import Integration
from app.modules.analytics.ports import (
    AnalyticsRepositoryPort,
    GoogleAnalyticsPort,
    MetricsClientPort,
    SearchConsolePort,
    UptimeProbePort,
)
from app.modules.analytics.schemas import (
    DocumentMetricsResponse,
    SiteAnalyticsResponse,
)
from app.modules.integrations.ports import GoogleOAuthPort


class AnalyticsService:
    """Application service aggregating multi-source analytics while enforcing BR-01 & BR-02."""

    def __init__(
        self,
        repo: AnalyticsRepositoryPort,
        metrics_client: MetricsClientPort,
        ga4_adapter: GoogleAnalyticsPort,
        gsc_adapter: SearchConsolePort,
        uptime_probe: UptimeProbePort,
        google_oauth: GoogleOAuthPort | None = None,
    ) -> None:
        self._repo = repo
        self._metrics_client = metrics_client
        self._ga4 = ga4_adapter
        self._gsc = gsc_adapter
        self._uptime = uptime_probe
        self._google_oauth = google_oauth

    async def _resolve_google_access_token(
        self, integration: Integration | None
    ) -> str | None:
        if integration is None or not integration.encrypted_access_token:
            return None
        try:
            access_token = decrypt_secret(integration.encrypted_access_token)
        except ValueError:
            return None

        now = datetime.now(timezone.utc)
        expires_at = integration.token_expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        if (
            expires_at is not None
            and expires_at <= now + timedelta(seconds=60)
            and integration.encrypted_refresh_token
            and self._google_oauth is not None
        ):
            try:
                refresh_token = decrypt_secret(integration.encrypted_refresh_token)
                refreshed = await self._google_oauth.refresh_access_token(refresh_token)
                new_access = refreshed.get("access_token")
                if new_access:
                    access_token = str(new_access)
                    integration.encrypted_access_token = encrypt_secret(access_token)
                    ttl = int(refreshed.get("expires_in") or 3600)
                    integration.token_expires_at = now + timedelta(seconds=ttl)
                    await self._repo.commit()
            except Exception:
                return None

        return access_token

    async def _fetch_ga4_block(
        self,
        property_id: str | None,
        access_token: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        if not property_id:
            return {
                "source": "ga4",
                "status": "not_configured",
                "detail": "Site has no ga4_property_id bound",
            }
        if not access_token:
            return {
                "source": "ga4",
                "status": "not_connected",
                "property_id": property_id,
                "detail": "Google OAuth integration is not connected",
            }
        return await self._ga4.fetch_report(
            access_token=access_token,
            property_id=property_id,
            date_from=date_from,
            date_to=date_to,
        )

    async def _fetch_gsc_block(
        self,
        site_url: str | None,
        access_token: str | None,
        date_from: str | None,
        date_to: str | None,
    ) -> dict[str, Any]:
        if not site_url:
            return {
                "source": "gsc",
                "status": "not_configured",
                "detail": "Site has no gsc_site_url bound",
            }
        if not access_token:
            return {
                "source": "gsc",
                "status": "not_connected",
                "site_url": site_url,
                "detail": "Google OAuth integration is not connected",
            }
        return await self._gsc.fetch_search_analytics(
            access_token=access_token,
            site_url=site_url,
            date_from=date_from,
            date_to=date_to,
        )

    async def _fetch_uptime_block(self, live_url: str | None) -> dict[str, Any]:
        if not live_url:
            return {
                "source": "uptime",
                "status": "not_configured",
                "detail": "Site has no live_url deployed",
            }
        return await self._uptime.check(live_url)

    @staticmethod
    def _unwrap_or_error(
        result: dict[str, Any] | BaseException, source: str
    ) -> dict[str, Any]:
        if isinstance(result, BaseException):
            return {
                "source": source,
                "status": "error",
                "detail": str(result),
            }
        result.setdefault("source", source)
        return result

    async def get_site_analytics(
        self,
        site_id: UUID,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> SiteAnalyticsResponse:
        site = await self._repo.get_site(site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")

        google_integration = await self._repo.get_google_integration()
        access_token = await self._resolve_google_access_token(google_integration)
        site_slug = site.metrics_site_slug or site.slug

        beacon_res, ga4_res, gsc_res, uptime_res = await asyncio.gather(
            self._metrics_client.get_site_metrics(
                site_slug, date_from=date_from, date_to=date_to
            ),
            self._fetch_ga4_block(
                site.ga4_property_id, access_token, date_from, date_to
            ),
            self._fetch_gsc_block(
                site.gsc_site_url, access_token, date_from, date_to
            ),
            self._fetch_uptime_block(site.live_url),
            return_exceptions=True,
        )

        return SiteAnalyticsResponse(
            site_id=site.id,
            site_slug=site.slug,
            date_from=date_from,
            date_to=date_to,
            beacon=self._unwrap_or_error(beacon_res, "beacon"),
            ga4=self._unwrap_or_error(ga4_res, "ga4"),
            gsc=self._unwrap_or_error(gsc_res, "gsc"),
            uptime=self._unwrap_or_error(uptime_res, "uptime"),
        )

    async def get_document_metrics(
        self,
        document_id: UUID,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> DocumentMetricsResponse:
        document = await self._repo.get_document(document_id)
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found")
        site = await self._repo.get_site(document.site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")

        site_slug = site.metrics_site_slug or site.slug
        doc_path = "/" if site.site_type == "landing" else f"/posts/{document.slug}"
        raw = await self._metrics_client.get_document_metrics(
            str(document.id),
            site_slug=site_slug,
            path=doc_path,
            date_from=date_from,
            date_to=date_to,
        )
        return DocumentMetricsResponse(
            document_id=str(document.id),
            site_id=site.id,
            site_slug=site_slug,
            source=str(raw.get("source") or "beacon"),
            provenance=raw.get("provenance")
            or {"source": "beacon", "channel": "BEACON", "site_slug": site_slug},
            views_total=int(raw.get("views_total", 0)),
            unique_visitors=int(raw.get("unique_visitors", 0)),
            sessions_total=int(raw.get("sessions_total", 0)),
            avg_dwell_time_sec=int(raw.get("avg_dwell_time_sec", 0)),
            bounce_rate_bp=int(raw.get("bounce_rate_bp", 0)),
        )
