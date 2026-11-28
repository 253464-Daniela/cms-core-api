from uuid import UUID

from fastapi import HTTPException

from app.core.crypto import encrypt_secret
from app.db.models import Integration, User
from app.modules.integrations.ports import IntegrationRepositoryPort
from app.modules.integrations.schemas import IntegrationCreate, IntegrationUpdate


class IntegrationService:
    """Application service managing encrypted external integrations."""

    def __init__(self, repo: IntegrationRepositoryPort) -> None:
        self._repo = repo

    async def list_integrations(
        self, provider: str | None = None
    ) -> list[Integration]:
        return await self._repo.list_integrations(provider=provider)

    async def get_integration(self, integration_id: UUID) -> Integration:
        integration = await self._repo.get_by_id(integration_id)
        if integration is None:
            raise HTTPException(status_code=404, detail="Integration not found")
        return integration

    async def create_integration(
        self, payload: IntegrationCreate, actor: User
    ) -> Integration:
        secret_access = payload.access_token or payload.webhook_secret
        fields = {
            "provider": payload.provider,
            "encrypted_access_token": (
                encrypt_secret(secret_access) if secret_access else None
            ),
            "encrypted_refresh_token": (
                encrypt_secret(payload.refresh_token)
                if payload.refresh_token
                else None
            ),
            "token_expires_at": payload.token_expires_at,
            "scopes": payload.scopes,
            "integration_metadata": payload.metadata,
        }
        integration = await self._repo.create_integration(
            user_id=actor.id, fields=fields
        )
        await self._repo.record_audit(
            actor.id,
            "INTEGRATION_CREATE",
            "integration",
            str(integration.id),
            {"provider": integration.provider},
        )
        await self._repo.commit()
        return integration

    async def update_integration(
        self, integration_id: UUID, payload: IntegrationUpdate, actor: User
    ) -> Integration:
        integration = await self.get_integration(integration_id)
        secret_access = payload.access_token or payload.webhook_secret
        if secret_access:
            integration.encrypted_access_token = encrypt_secret(secret_access)
        if payload.refresh_token:
            integration.encrypted_refresh_token = encrypt_secret(
                payload.refresh_token
            )
        if payload.token_expires_at is not None:
            integration.token_expires_at = payload.token_expires_at
        if payload.scopes is not None:
            integration.scopes = payload.scopes
        if payload.metadata is not None:
            integration.integration_metadata = payload.metadata

        await self._repo.record_audit(
            actor.id,
            "INTEGRATION_UPDATE",
            "integration",
            str(integration.id),
            {"provider": integration.provider},
        )
        await self._repo.commit()
        return integration

    async def delete_integration(self, integration_id: UUID, actor: User) -> None:
        integration = await self.get_integration(integration_id)
        provider = integration.provider
        await self._repo.delete_integration(integration)
        await self._repo.record_audit(
            actor.id,
            "INTEGRATION_DELETE",
            "integration",
            str(integration_id),
            {"provider": provider},
        )
        await self._repo.commit()
