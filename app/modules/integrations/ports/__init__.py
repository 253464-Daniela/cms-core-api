from typing import Any, Protocol
from uuid import UUID

from app.db.models import Integration, Site


class GoogleOAuthPort(Protocol):
    def build_authorize_url(self, state: str | None = None) -> tuple[str, str]: ...

    async def exchange_code(self, code: str) -> dict[str, Any]: ...

    async def refresh_access_token(self, refresh_token: str) -> dict[str, Any]: ...

    async def revoke_token(self, token: str) -> bool: ...


class IntegrationRepositoryPort(Protocol):
    async def list_integrations(
        self, provider: str | None = None
    ) -> list[Integration]: ...

    async def get_by_id(self, integration_id: UUID) -> Integration | None: ...

    async def get_by_provider(self, provider: str) -> Integration | None: ...

    async def get_site(self, site_id: UUID) -> Site | None: ...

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
