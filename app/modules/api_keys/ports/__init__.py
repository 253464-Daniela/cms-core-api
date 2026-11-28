from typing import Any, Protocol
from uuid import UUID

from app.db.models import ApiKey, Site


class ApiKeyRepositoryPort(Protocol):
    async def list_api_keys(self) -> list[ApiKey]: ...

    async def get_by_id(self, key_id: UUID) -> ApiKey | None: ...

    async def get_by_hash(self, key_hash: str) -> ApiKey | None: ...

    async def create_api_key(
        self,
        *,
        user_id: UUID,
        name: str,
        key_prefix: str,
        key_hash: str,
        scopes: list[str],
    ) -> ApiKey: ...

    async def list_public_sites(self) -> list[Site]: ...

    async def record_audit(
        self,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None: ...

    async def commit(self) -> None: ...
