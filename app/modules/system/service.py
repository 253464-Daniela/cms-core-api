import asyncio

from app.core.config import Settings
from app.modules.system.ports import DownstreamProbePort
from app.modules.system.schemas import WarmupResponse


class SystemWarmupService:
    """Application service that wakes up static-sites-generator and metrics-navigation."""

    def __init__(self, probe: DownstreamProbePort, settings: Settings) -> None:
        self._probe = probe
        self._settings = settings

    async def warmup(self) -> WarmupResponse:
        ssg_headers = (
            {"X-Internal-Key": self._settings.internal_service_key}
            if self._settings.internal_service_key
            else {}
        )
        metrics_headers = (
            {"X-Admin-Key": self._settings.metrics_admin_key}
            if self._settings.metrics_admin_key
            else {}
        )
        probes = await asyncio.gather(
            self._probe.check_health(
                "static-sites-generator", self._settings.ssg_base_url, ssg_headers
            ),
            self._probe.check_health(
                "metrics-navigation", self._settings.metrics_base_url, metrics_headers
            ),
        )
        return WarmupResponse(
            status="ok" if all(p.status == "ok" for p in probes) else "degraded",
            services={p.service: p for p in probes},
        )
