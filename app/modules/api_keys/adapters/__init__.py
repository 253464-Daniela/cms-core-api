from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_audit_event
from app.db.models import ApiKey, Site


class SqlAlchemyApiKeyRepository:
    """SQLAlchemy adapter for API keys and public site queries."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def list_api_keys(self) -> list[ApiKey]:
        result = await self._db.execute(select(ApiKey).order_by(ApiKey.created_at))
        return list(result.scalars().all())

    async def get_by_id(self, key_id: UUID) -> ApiKey | None:
        return await self._db.get(ApiKey, key_id)

    async def get_by_hash(self, key_hash: str) -> ApiKey | None:
        result = await self._db.execute(
            select(ApiKey).where(ApiKey.key_hash == key_hash)
        )
        return result.scalar_one_or_none()

    async def create_api_key(
        self,
        *,
        user_id: UUID,
        name: str,
        key_prefix: str,
        key_hash: str,
        scopes: list[str],
    ) -> ApiKey:
        api_key = ApiKey(
            id=uuid4(),
            user_id=user_id,
            name=name,
            key_prefix=key_prefix,
            key_hash=key_hash,
            scopes=scopes,
        )
        self._db.add(api_key)
        await self._db.flush()
        return api_key

    async def list_public_sites(self) -> list[Site]:
        result = await self._db.execute(select(Site).order_by(Site.created_at))
        return list(result.scalars().all())

    async def record_audit(
        self,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        await log_audit_event(self._db, actor_id, action, resource_type, resource_id, details)

    async def commit(self) -> None:
        await self._db.commit()
