from typing import Any, Protocol
from uuid import UUID

from app.db.models import Document, Integration, Site


class MetricsClientPort(Protocol):
    async def get_site_metrics(
        self,
        site_slug: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]: ...

    async def get_document_metrics(
        self,
        document_id: str,
        *,
        site_slug: str | None = None,
        path: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]: ...


class GoogleAnalyticsPort(Protocol):
    async def fetch_report(
        self,
        *,
        access_token: str,
        property_id: str,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]: ...


class SearchConsolePort(Protocol):
    async def fetch_search_analytics(
        self,
        *,
        access_token: str,
        site_url: str,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]: ...


class UptimeProbePort(Protocol):
    async def check(self, url: str) -> dict[str, Any]: ...


class AnalyticsRepositoryPort(Protocol):
    async def get_site(self, site_id: UUID) -> Site | None: ...

    async def get_document(self, document_id: UUID) -> Document | None: ...

    async def get_google_integration(self) -> Integration | None: ...

    async def commit(self) -> None: ...
