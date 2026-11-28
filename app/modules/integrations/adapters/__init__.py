from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_audit_event
from app.db.models import Integration, Site


class SqlAlchemyIntegrationRepository:
    """SQLAlchemy adapter for encrypted deployment and OAuth integrations."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def list_integrations(
        self, provider: str | None = None
    ) -> list[Integration]:
        stmt = select(Integration).order_by(Integration.updated_at.desc())
        if provider:
            stmt = stmt.where(Integration.provider == provider)
        result = await self._db.execute(stmt)
        return list(result.scalars().all())

    async def get_by_id(self, integration_id: UUID) -> Integration | None:
        return await self._db.get(Integration, integration_id)

    async def get_by_provider(self, provider: str) -> Integration | None:
        result = await self._db.execute(
            select(Integration)
            .where(Integration.provider == provider)
            .order_by(Integration.updated_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_site(self, site_id: UUID) -> Site | None:
        return await self._db.get(Site, site_id)

    async def create_integration(
        self, *, user_id: UUID, fields: dict[str, Any]
    ) -> Integration:
        integration = Integration(id=uuid4(), user_id=user_id, **fields)
        self._db.add(integration)
        await self._db.flush()
        return integration

    async def delete_integration(self, integration: Integration) -> None:
        await self._db.delete(integration)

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
