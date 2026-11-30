from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_audit_event
from app.db.models import (
    DeployTarget,
    Deployment,
    Document,
    DocumentRevision,
    Integration,
    Site,
    Template,
)


class SqlAlchemyPublishingRepository:
    """SQLAlchemy adapter for publishing orchestration and webhook updates."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def get_site(self, site_id: UUID) -> Site | None:
        return await self._db.get(Site, site_id)

    async def get_document(self, document_id: UUID) -> Document | None:
        return await self._db.get(Document, document_id)

    async def get_latest_site_document(self, site_id: UUID) -> Document | None:
        result = await self._db.execute(
            select(Document)
            .where(Document.site_id == site_id)
            .order_by(Document.updated_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_latest_integration(self, provider: str) -> Integration | None:
        result = await self._db.execute(
            select(Integration)
            .where(Integration.provider == provider)
            .order_by(Integration.updated_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_deploy_target(self, target_id: UUID) -> DeployTarget | None:
        return await self._db.get(DeployTarget, target_id)

    async def get_site_template(self, site_id: UUID) -> Template | None:
        result = await self._db.execute(
            select(Template)
            .where(Template.target_site_id == site_id)
            .order_by(Template.updated_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def get_deployment(self, deployment_id: UUID) -> Deployment | None:
        return await self._db.get(Deployment, deployment_id)

    async def list_deployments(self, site_id: UUID) -> list[Deployment]:
        result = await self._db.execute(
            select(Deployment)
            .where(Deployment.site_id == site_id)
            .order_by(Deployment.created_at.desc())
        )
        return list(result.scalars().all())

    async def create_deployment(
        self,
        *,
        site_id: UUID,
        document_id: UUID | None,
        triggered_by: UUID,
        provider: str,
        artifact_sha256: str | None,
        status: str,
    ) -> Deployment:
        deployment = Deployment(
            id=uuid4(),
            site_id=site_id,
            document_id=document_id,
            triggered_by=triggered_by,
            provider=provider,
            artifact_sha256=artifact_sha256,
            status=status,
        )
        self._db.add(deployment)
        await self._db.flush()
        return deployment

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
    ) -> None:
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
