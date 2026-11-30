from uuid import UUID

from fastapi import HTTPException

from app.db.models import Template, User
from app.modules.templates.ports import TemplateRepositoryPort
from app.modules.templates.schemas import TemplateCreate, TemplateUpdate


class TemplateService:
    """Application service for 3-layer templates CRUD."""

    def __init__(self, repo: TemplateRepositoryPort) -> None:
        self._repo = repo

    async def list_templates(self) -> list[Template]:
        return await self._repo.list_templates()

    async def create_template(self, payload: TemplateCreate, actor: User) -> Template:
        template = await self._repo.create_template(
            owner_id=actor.id,
            fields=payload.model_dump(exclude_none=True),
        )
        await self._repo.record_audit(
            actor.id,
            "TEMPLATE_CREATE",
            "template",
            str(template.id),
            {"name": template.name},
        )
        await self._repo.commit()
        return template

    async def get_template(self, template_id: UUID) -> Template:
        template = await self._repo.get_by_id(template_id)
        if template is None:
            raise HTTPException(status_code=404, detail="Template not found")
        return template

    async def update_template(
        self, template_id: UUID, payload: TemplateUpdate, actor: User
    ) -> Template:
        template = await self.get_template(template_id)
        raw_updates = payload.model_dump(exclude_unset=True)
        updates = {
            k: v
            for k, v in raw_updates.items()
            if v is not None or k == "target_site_id"
        }
        for field, value in updates.items():
            setattr(template, field, value)
        await self._repo.record_audit(
            actor.id,
            "TEMPLATE_UPDATE",
            "template",
            str(template.id),
            {"updated_fields": sorted(updates)},
        )
        await self._repo.commit()
        return template

    async def delete_template(self, template_id: UUID, actor: User) -> None:
        template = await self.get_template(template_id)
        name = template.name
        await self._repo.delete_template(template)
        await self._repo.record_audit(
            actor.id,
            "TEMPLATE_DELETE",
            "template",
            str(template_id),
            {"name": name},
        )
        await self._repo.commit()
