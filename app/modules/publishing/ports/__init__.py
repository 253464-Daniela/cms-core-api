from typing import Any, Protocol


class SsgClientPort(Protocol):
    """Outbound port for communicating with static-sites-generator (:8001)."""

    async def create_page(self, snapshot: dict[str, Any]) -> dict[str, Any]: ...

    async def get_page_content(self, page_id: str) -> bytes | None: ...

    async def verify_page(self, page_id: str) -> dict[str, Any] | None: ...
