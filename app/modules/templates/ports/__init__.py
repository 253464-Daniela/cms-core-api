from typing import Any, Protocol
from uuid import UUID

from app.db.models import Template


class TemplateRepositoryPort(Protocol):
    async def list_templates(self) -> list[Template]: ...

    async def get_by_id(self, template_id: UUID) -> Template | None: ...

    async def create_template(
        self, *, owner_id: UUID, fields: dict[str, Any]
    ) -> Template: ...

    async def delete_template(self, template: Template) -> None: ...

    async def record_audit(
        self,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...
