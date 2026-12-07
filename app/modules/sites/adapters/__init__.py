from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_audit_event
from app.db.models import Deployment, Document, Site, Template


class SqlAlchemySiteRepository:
    """SQLAlchemy adapter for sites persistence."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def list_sites(self) -> list[Site]:
        result = await self._db.execute(select(Site).order_by(Site.created_at))
        return list(result.scalars().all())

    async def get_by_id(self, site_id: UUID) -> Site | None:
        return await self._db.get(Site, site_id)

    async def create_site(self, *, owner_id: UUID, fields: dict[str, Any]) -> Site:
        site = Site(id=uuid4(), owner_id=owner_id, **fields)
        self._db.add(site)
        await self._db.flush()
        return site

    async def delete_site(self, site: Site) -> None:
        await self._db.execute(
            update(Template)
            .where(Template.target_site_id == site.id)
            .values(target_site_id=None)
        )
        site_doc_ids = select(Document.id).where(Document.site_id == site.id)
        await self._db.execute(
            update(Deployment)
            .where(Deployment.document_id.in_(site_doc_ids))
            .values(document_id=None)
        )
        await self._db.delete(site)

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

    async def rollback(self) -> None:
        await self._db.rollback()
