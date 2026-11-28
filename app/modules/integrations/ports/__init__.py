from typing import Any, Protocol
from uuid import UUID

from app.db.models import Integration


class IntegrationRepositoryPort(Protocol):
    async def list_integrations(
        self, provider: str | None = None
    ) -> list[Integration]: ...

    async def get_by_id(self, integration_id: UUID) -> Integration | None: ...

    async def create_integration(
        self, *, user_id: UUID, fields: dict[str, Any]
    ) -> Integration: ...

    async def delete_integration(self, integration: Integration) -> None: ...

    async def record_audit(
        self,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None: ...

    async def commit(self) -> None: ...
