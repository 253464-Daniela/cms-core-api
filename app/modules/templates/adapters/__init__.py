from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_audit_event
from app.db.models import Template


class SqlAlchemyTemplateRepository:
    """SQLAlchemy adapter for 3-layer template persistence."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def list_templates(self) -> list[Template]:
        result = await self._db.execute(select(Template).order_by(Template.created_at))
        return list(result.scalars().all())

    async def get_by_id(self, template_id: UUID) -> Template | None:
        return await self._db.get(Template, template_id)

    async def create_template(
        self, *, owner_id: UUID, fields: dict[str, Any]
    ) -> Template:
        template = Template(id=uuid4(), owner_id=owner_id, **fields)
        self._db.add(template)
        await self._db.flush()
        return template

    async def delete_template(self, template: Template) -> None:
        await self._db.delete(template)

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
