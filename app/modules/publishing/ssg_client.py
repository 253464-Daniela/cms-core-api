from typing import Any

import httpx
from fastapi import HTTPException

from app.core.config import Settings

_SSG_TIMEOUT = httpx.Timeout(45.0)


class HttpxSsgClient:
    """Async HTTP adapter for static-sites-generator with cold-start timeouts and X-Internal-Key."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = settings.ssg_base_url.rstrip("/")
        self._internal_key = settings.internal_service_key
        self._transport = transport or httpx.AsyncHTTPTransport(retries=1)

    def _headers(self) -> dict[str, str]:
        return {"X-Internal-Key": self._internal_key}

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._base_url,
            timeout=_SSG_TIMEOUT,
            transport=self._transport,
            follow_redirects=False,
        )

    async def create_page(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        async with self._client() as client:
            try:
                response = await client.post(
                    "/api/v1/pages",
                    json=snapshot,
                    headers=self._headers(),
                )
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502,
                    detail="static-sites-generator unavailable during compilation",
                ) from exc

        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"static-sites-generator compile error ({response.status_code})",
            )
        return response.json()

    async def get_page_content(self, page_id: str) -> bytes | None:
        async with self._client() as client:
            try:
                response = await client.get(
                    f"/api/v1/pages/{page_id}/content",
                    headers=self._headers(),
                )
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502,
                    detail="static-sites-generator unavailable while fetching preview",
                ) from exc

        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"static-sites-generator preview error ({response.status_code})",
            )
        return response.content

    async def verify_page(self, page_id: str) -> dict[str, Any] | None:
        async with self._client() as client:
            try:
                response = await client.get(
                    f"/api/v1/pages/{page_id}/verify",
                    headers=self._headers(),
                )
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502,
                    detail="static-sites-generator unavailable during verification",
                ) from exc

        if response.status_code == 404:
            return None
        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"static-sites-generator verify error ({response.status_code})",
            )
        return response.json()
