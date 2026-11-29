from typing import Any

import httpx
from fastapi import HTTPException

from app.core.config import Settings

_METRICS_TIMEOUT = httpx.Timeout(45.0)


class HttpxMetricsClient:
    """Async HTTP adapter for metrics-navigation (:8000) with cold-start timeouts and X-Internal-Key."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = settings.metrics_base_url.rstrip("/")
        self._internal_key = settings.internal_service_key
        self._admin_key = settings.metrics_admin_key
        self._transport = transport or httpx.AsyncHTTPTransport(retries=1)

    def _headers(self) -> dict[str, str]:
        headers = {"X-Internal-Key": self._internal_key}
        if self._admin_key:
            headers["X-Admin-Key"] = self._admin_key
        return headers

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=_METRICS_TIMEOUT,
            transport=self._transport,
            follow_redirects=False,
        )

    async def get_site_metrics(
        self,
        site_slug: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        params = {
            k: v
            for k, v in (("date_from", date_from), ("date_to", date_to))
            if v
        }
        async with self._client() as client:
            try:
                response = await client.get(
                    f"/api/v1/sites/{site_slug}/metrics",
                    params=params,
                    headers=self._headers(),
                )
            except httpx.HTTPError as exc:
                return {
                    "source": "beacon",
                    "status": "error",
                    "site_slug": site_slug,
                    "detail": f"metrics-navigation unreachable: {exc}",
                }

        if response.status_code == 404:
            return {
                "source": "beacon",
                "status": "not_configured",
                "site_slug": site_slug,
                "detail": "Site not registered in metrics-navigation",
            }
        if response.status_code >= 400:
            return {
                "source": "beacon",
                "status": "error",
                "site_slug": site_slug,
                "detail": f"metrics-navigation returned {response.status_code}",
            }

        payload = response.json()
        payload.setdefault("source", "beacon")
        payload["status"] = "ok"
        return payload

    async def get_document_metrics(
        self,
        document_id: str,
        *,
        site_slug: str | None = None,
        path: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        params = {
            k: v
            for k, v in (
                ("site_slug", site_slug),
                ("path", path),
                ("date_from", date_from),
                ("date_to", date_to),
            )
            if v
        }
        async with self._client() as client:
            try:
                response = await client.get(
                    f"/api/v1/documents/{document_id}/metrics",
                    params=params,
                    headers=self._headers(),
                )
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502,
                    detail="metrics-navigation unavailable while fetching document metrics",
                ) from exc

        if response.status_code == 404:
            return {
                "document_id": document_id,
                "site_slug": site_slug,
                "source": "beacon",
                "status": "not_configured",
                "provenance": {
                    "source": "beacon",
                    "channel": "BEACON",
                    "site_slug": site_slug,
                },
                "views_total": 0,
                "unique_visitors": 0,
                "sessions_total": 0,
                "avg_dwell_time_sec": 0,
                "bounce_rate_bp": 0,
            }
        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"metrics-navigation document metrics error ({response.status_code})",
            )
        payload = response.json()
        payload.setdefault("source", "beacon")
        return payload

    async def ensure_site_beacon(
        self,
        site_slug: str,
        site_name: str,
    ) -> str | None:
        """Best-effort: register site + ABIERTO_CON_CUOTA beacon channel in metrics-navigation."""
        if not self._base_url or not self._internal_key:
            return None
        create_site_q = (
            "mutation($input: CrearSitioInput!) { crearSitio(input: $input) { slug } }"
        )
        create_channel_q = (
            "mutation($input: CrearCanalInput!) { crearCanal(input: $input) { clavePublica } }"
        )
        async with self._client() as client:
            try:
                await client.post(
                    "/v1/query",
                    headers=self._headers(),
                    json={
                        "query": create_site_q,
                        "variables": {
                            "input": {"slug": site_slug, "nombre": site_name or site_slug}
                        },
                    },
                )
                ch_resp = await client.post(
                    "/v1/query",
                    headers=self._headers(),
                    json={
                        "query": create_channel_q,
                        "variables": {
                            "input": {
                                "sitioSlug": site_slug,
                                "tipo": "BEACON",
                                "modoOrigen": "ABIERTO_CON_CUOTA",
                            }
                        },
                    },
                )
            except httpx.HTTPError:
                return None

        if ch_resp.status_code >= 400:
            return None
        data = ch_resp.json().get("data") or {}
        canal_creado = data.get("crearCanal") or {}
        key = canal_creado.get("clavePublica")
        return str(key) if key else None
