import time
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Document, Integration, Site


class SqlAlchemyAnalyticsRepository:
    """SQLAlchemy adapter for reading site, document, and Google integration state."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_site(self, site_id: UUID) -> Site | None:
        return await self._db.get(Site, site_id)

    async def get_document(self, document_id: UUID) -> Document | None:
        return await self._db.get(Document, document_id)

    async def get_google_integration(self) -> Integration | None:
        result = await self._db.execute(
            select(Integration)
            .where(Integration.provider == "google")
            .order_by(Integration.updated_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def commit(self) -> None:
        await self._db.commit()


class HttpxUptimeProbeAdapter:
    """HTTP availability ping adapter for deployed live_url monitoring."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport or httpx.AsyncHTTPTransport(retries=1)

    async def check(self, url: str) -> dict[str, Any]:
        started = time.monotonic()
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10.0),
            transport=self._transport,
            follow_redirects=True,
        ) as client:
            try:
                response = await client.get(url)
                latency_ms = round((time.monotonic() - started) * 1000)
                is_up = response.status_code < 400
                return {
                    "source": "uptime",
                    "status": "ok" if is_up else "down",
                    "url": url,
                    "status_code": response.status_code,
                    "latency_ms": latency_ms,
                }
            except httpx.HTTPError as exc:
                latency_ms = round((time.monotonic() - started) * 1000)
                return {
                    "source": "uptime",
                    "status": "down",
                    "url": url,
                    "status_code": None,
                    "latency_ms": latency_ms,
                    "detail": str(exc),
                }
