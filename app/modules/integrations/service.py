from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException

from app.core.crypto import decrypt_secret, encrypt_secret
from app.db.models import Integration, Site, User
from app.modules.integrations.ports import (
    GoogleOAuthPort,
    IntegrationRepositoryPort,
)
from app.modules.integrations.schemas import (
    GoogleSiteBindingRequest,
    IntegrationCreate,
    IntegrationUpdate,
)


class IntegrationService:
    """Application service managing encrypted external integrations and Google OAuth."""

    def __init__(
        self,
        repo: IntegrationRepositoryPort,
        google_oauth: GoogleOAuthPort | None = None,
    ) -> None:
        self._repo = repo
        self._google_oauth = google_oauth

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

    async def start_google_oauth(
        self, actor: User, state: str | None = None
    ) -> tuple[str, str]:
        if self._google_oauth is None:
            raise HTTPException(
                status_code=503, detail="Google OAuth client not configured"
            )
        auth_url, resolved_state = self._google_oauth.build_authorize_url(state)
        await self._repo.record_audit(
            actor.id,
            "GOOGLE_OAUTH_START",
            "integration",
            None,
            {"provider": "google"},
        )
        await self._repo.commit()
        return auth_url, resolved_state

    async def complete_google_oauth(
        self, code: str, actor: User
    ) -> Integration:
        if self._google_oauth is None:
            raise HTTPException(
                status_code=503, detail="Google OAuth client not configured"
            )
        tokens = await self._google_oauth.exchange_code(code)
        access_token = tokens.get("access_token")
        if not access_token:
            raise HTTPException(
                status_code=502, detail="Google OAuth response missing access_token"
            )
        refresh_token = tokens.get("refresh_token")
        expires_in = int(tokens.get("expires_in") or 3600)
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in)
        raw_scope = str(tokens.get("scope") or "")
        scopes = [item for item in raw_scope.split() if item]

        existing = await self._repo.get_by_provider("google")
        if existing is not None:
            existing.user_id = actor.id
            existing.encrypted_access_token = encrypt_secret(access_token)
            if refresh_token:
                existing.encrypted_refresh_token = encrypt_secret(refresh_token)
            existing.token_expires_at = expires_at
            if scopes:
                existing.scopes = scopes
            existing.integration_metadata = {"connected": True}
            integration = existing
        else:
            integration = await self._repo.create_integration(
                user_id=actor.id,
                fields={
                    "provider": "google",
                    "encrypted_access_token": encrypt_secret(access_token),
                    "encrypted_refresh_token": (
                        encrypt_secret(refresh_token) if refresh_token else None
                    ),
                    "token_expires_at": expires_at,
                    "scopes": scopes,
                    "integration_metadata": {"connected": True},
                },
            )

        await self._repo.record_audit(
            actor.id,
            "GOOGLE_OAUTH_CONNECTED",
            "integration",
            str(integration.id),
            {"provider": "google", "scopes": scopes},
        )
        await self._repo.commit()
        return integration

    async def revoke_google_oauth(self, actor: User) -> None:
        items = await self._repo.list_integrations(provider="google")
        for item in items:
            if self._google_oauth is not None:
                token_to_revoke = None
                if item.encrypted_refresh_token:
                    try:
                        token_to_revoke = decrypt_secret(item.encrypted_refresh_token)
                    except ValueError:
                        token_to_revoke = None
                elif item.encrypted_access_token:
                    try:
                        token_to_revoke = decrypt_secret(item.encrypted_access_token)
                    except ValueError:
                        token_to_revoke = None
                if token_to_revoke:
                    await self._google_oauth.revoke_token(token_to_revoke)
            await self._repo.delete_integration(item)

        await self._repo.record_audit(
            actor.id,
            "GOOGLE_OAUTH_REVOKED",
            "integration",
            None,
            {"provider": "google", "revoked_count": len(items)},
        )
        await self._repo.commit()

    async def bind_google_to_site(
        self, site_id: UUID, payload: GoogleSiteBindingRequest, actor: User
    ) -> Site:
        site = await self._repo.get_site(site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")
        if payload.ga4_measurement_id is not None:
            site.ga4_measurement_id = payload.ga4_measurement_id
        if payload.ga4_property_id is not None:
            site.ga4_property_id = payload.ga4_property_id
        if payload.gsc_site_url is not None:
            site.gsc_site_url = payload.gsc_site_url
        await self._repo.record_audit(
            actor.id,
            "SITE_GOOGLE_BINDING",
            "site",
            str(site.id),
            {
                "ga4_measurement_id": site.ga4_measurement_id,
                "ga4_property_id": site.ga4_property_id,
                "gsc_site_url": site.gsc_site_url,
            },
        )
        await self._repo.commit()
        return site
