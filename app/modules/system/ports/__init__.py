from typing import Protocol

from app.modules.system.schemas import ServiceProbe


class DownstreamProbePort(Protocol):
    async def check_health(
        self, name: str, base_url: str, headers: dict[str, str]
    ) -> ServiceProbe: ...
