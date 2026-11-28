from typing import Any, Protocol
from uuid import UUID

from app.db.models import Site


class SiteRepositoryPort(Protocol):
    async def list_sites(self) -> list[Site]: ...

    async def get_by_id(self, site_id: UUID) -> Site | None: ...

    async def create_site(self, *, owner_id: UUID, fields: dict[str, Any]) -> Site: ...

    async def delete_site(self, site: Site) -> None: ...

    async def record_audit(
        self,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...
