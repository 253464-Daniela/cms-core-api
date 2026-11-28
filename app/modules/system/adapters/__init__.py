import httpx

from app.modules.system.schemas import ServiceProbe

_TIMEOUT = httpx.Timeout(45.0)


class HttpxDownstreamProbeAdapter:
    """Async HTTP adapter for probing sibling Render services with cold-start tolerance."""

    async def check_health(
        self, name: str, base_url: str, headers: dict[str, str]
    ) -> ServiceProbe:
        async with httpx.AsyncClient(
            timeout=_TIMEOUT,
            transport=httpx.AsyncHTTPTransport(retries=1),
            follow_redirects=False,
        ) as client:
            try:
                response = await client.get(
                    f"{base_url.rstrip('/')}/health", headers=headers
                )
            except httpx.HTTPError:
                return ServiceProbe(service=name, status="error")

        return ServiceProbe(
            service=name,
            status="ok" if response.status_code < 400 else "error",
            status_code=response.status_code,
        )
