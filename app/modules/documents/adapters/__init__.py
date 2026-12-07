from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_audit_event
from app.db.models import Deployment, Document, DocumentRevision, Site, Template


class SqlAlchemyDocumentRepository:
    """SQLAlchemy adapter for documents and document revisions."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_site(self, site_id: UUID) -> Site | None:
        return await self._db.get(Site, site_id)

    async def get_site_template(self, site_id: UUID) -> Template | None:
        result = await self._db.execute(
            select(Template)
            .where(Template.target_site_id == site_id)
            .order_by(Template.updated_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def list_documents(self, site_id: UUID) -> list[Document]:
        result = await self._db.execute(
            select(Document)
            .where(Document.site_id == site_id)
            .order_by(Document.updated_at)
        )
        return list(result.scalars().all())

    async def get_document(self, document_id: UUID) -> Document | None:
        return await self._db.get(Document, document_id)

    async def create_document(
        self, *, site_id: UUID, fields: dict[str, Any]
    ) -> Document:
        document = Document(id=uuid4(), site_id=site_id, **fields)
        self._db.add(document)
        await self._db.flush()
        return document

    async def delete_document(self, document: Document) -> None:
        await self._db.execute(
            update(Deployment)
            .where(Deployment.document_id == document.id)
            .values(document_id=None)
        )
        await self._db.delete(document)

    async def get_next_revision_version(self, document_id: UUID) -> int:
        result = await self._db.execute(
            select(func.max(DocumentRevision.version)).where(
                DocumentRevision.document_id == document_id
            )
        )
        current_max = result.scalar_one_or_none()
        return (current_max or 0) + 1

    async def create_revision(
        self,
        *,
        document: Document,
        version: int,
        author_id: UUID | None,
        change_summary: str | None,
    ) -> DocumentRevision:
        revision = DocumentRevision(
            id=uuid4(),
            document_id=document.id,
            version=version,
            slug=document.slug,
            title=document.title,
            excerpt=document.excerpt,
            status=document.status,
            seo_title=document.seo_title,
            seo_desc=document.seo_desc,
            blocks_json=document.blocks_json,
            author_id=author_id,
            change_summary=change_summary,
        )
        self._db.add(revision)
        await self._db.flush()
        return revision

    async def list_revisions(self, document_id: UUID) -> list[DocumentRevision]:
        result = await self._db.execute(
            select(DocumentRevision)
            .where(DocumentRevision.document_id == document_id)
            .order_by(DocumentRevision.version)
        )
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

    async def rollback(self) -> None:
        await self._db.rollback()
