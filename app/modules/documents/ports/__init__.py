from typing import Any, Protocol
from uuid import UUID

from app.db.models import Document, DocumentRevision, Site, Template


class DocumentRepositoryPort(Protocol):
    async def get_site(self, site_id: UUID) -> Site | None: ...

    async def get_site_template(self, site_id: UUID) -> Template | None: ...

    async def list_documents(self, site_id: UUID) -> list[Document]: ...

    async def get_document(self, document_id: UUID) -> Document | None: ...

    async def create_document(
        self, *, site_id: UUID, fields: dict[str, Any]
    ) -> Document: ...

    async def delete_document(self, document: Document) -> None: ...

    async def get_next_revision_version(self, document_id: UUID) -> int: ...

    async def create_revision(
        self,
        *,
        document: Document,
        version: int,
        author_id: UUID | None,
        change_summary: str | None,
    ) -> DocumentRevision: ...

    async def list_revisions(self, document_id: UUID) -> list[DocumentRevision]: ...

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
