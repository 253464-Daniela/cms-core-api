import secrets
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException

from app.core.crypto import sha256_hex
from app.db.models import ApiKey, Site, User
from app.modules.api_keys.ports import ApiKeyRepositoryPort
from app.modules.api_keys.schemas import ApiKeyCreate, ApiKeyCreated


class ApiKeyService:
    """Application service for prefixed API key lifecycle and scope verification."""

    def __init__(self, repo: ApiKeyRepositoryPort) -> None:
        self._repo = repo

    async def create_api_key(
        self, payload: ApiKeyCreate, actor: User
    ) -> ApiKeyCreated:
        raw_key = f"cms_{secrets.token_urlsafe(32)}"
        scopes = list(payload.scopes)
        api_key = await self._repo.create_api_key(
            user_id=actor.id,
            name=payload.name,
            key_prefix=raw_key[:12],
            key_hash=sha256_hex(raw_key),
            scopes=scopes,
        )
        await self._repo.record_audit(
            actor.id,
            "API_KEY_CREATE",
            "api_key",
            str(api_key.id),
            {"name": api_key.name, "key_prefix": api_key.key_prefix},
        )
        await self._repo.commit()
        return ApiKeyCreated(
            id=api_key.id,
            name=api_key.name,
            key_prefix=api_key.key_prefix,
            scopes=scopes,
            raw_key=raw_key,
        )

    async def list_api_keys(self) -> list[ApiKey]:
        return await self._repo.list_api_keys()

    async def revoke_api_key(self, key_id: UUID, actor: User) -> ApiKey:
        api_key = await self._repo.get_by_id(key_id)
        if api_key is None:
            raise HTTPException(status_code=404, detail="API key not found")
        api_key.revoked_at = datetime.now(timezone.utc)
        await self._repo.record_audit(
            actor.id,
            "API_KEY_REVOKE",
            "api_key",
            str(api_key.id),
            {"name": api_key.name},
        )
        await self._repo.commit()
        return api_key

    async def authenticate_scope(self, raw_key: str | None, required_scope: str) -> ApiKey:
        if not raw_key:
            raise HTTPException(status_code=401, detail="Missing API key")
        api_key = await self._repo.get_by_hash(sha256_hex(raw_key))
        if api_key is None or api_key.revoked_at is not None:
            raise HTTPException(status_code=401, detail="Invalid API key")
        scopes = api_key.scopes if isinstance(api_key.scopes, list) else []
        if required_scope not in scopes:
            raise HTTPException(status_code=403, detail="Insufficient scope")
        api_key.last_used_at = datetime.now(timezone.utc)
        await self._repo.commit()
        return api_key

    async def list_public_sites(self) -> list[Site]:
        return await self._repo.list_public_sites()
