from typing import Any
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.core.crypto import decrypt_secret
from app.db.models import Document, DocumentRevision, Site, User
from app.modules.documents.mapper import map_document_to_ssg_snapshot
from app.modules.documents.ports import DocumentRepositoryPort
from app.modules.documents.schemas import DocumentCreate, DocumentUpdate
from app.modules.publishing.ports import SsgClientPort


class DocumentService:
    """Application service for document CRUD, revisions, snapshots, and SSG preview."""

    def __init__(
        self,
        repo: DocumentRepositoryPort,
        settings: Settings,
        ssg_client: SsgClientPort | None = None,
    ) -> None:
        self._repo = repo
        self._settings = settings
        self._ssg_client = ssg_client

    async def _require_site(self, site_id: UUID) -> Site:
        site = await self._repo.get_site(site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")
        return site

    def _require_ssg_client(self) -> SsgClientPort:
        if self._ssg_client is None:
            raise HTTPException(
                status_code=503, detail="SSG preview client is not configured"
            )
        return self._ssg_client

    def _build_snapshot_payload(
        self, document: Document, site: Site, template: Any = None
    ) -> dict[str, Any]:
        beacon_key = ""
        if site.metrics_beacon_key_enc:
            try:
                beacon_key = decrypt_secret(site.metrics_beacon_key_enc)
            except ValueError:
                beacon_key = ""
        beacon_url = f"{self._settings.metrics_base_url.rstrip('/')}/v1/beacon.js"
        snapshot = map_document_to_ssg_snapshot(
            document,
            site,
            beacon_url=beacon_url,
            beacon_key=beacon_key,
            template=template,
        )
        if document.ssg_page_id:
            snapshot["page_id"] = document.ssg_page_id
        return snapshot

    async def _compile_and_persist_preview(
        self,
        document: Document,
        site: Site,
        actor_id: UUID | None,
        audit_action: str,
    ) -> tuple[bytes, str, str]:
        client = self._require_ssg_client()
        get_tpl = getattr(self._repo, "get_site_template", None)
        site_template = await get_tpl(site.id) if callable(get_tpl) else None
        snapshot = self._build_snapshot_payload(document, site, template=site_template)
        created = await client.create_page(snapshot)

        page_id = str(created.get("page_id") or "")
        if not page_id:
            raise HTTPException(
                status_code=502,
                detail="static-sites-generator response missing page_id",
            )
        sha256_hash = str(created.get("checksum_sha256") or "")

        document.ssg_page_id = page_id
        if sha256_hash:
            document.last_artifact_sha256 = sha256_hash

        await self._repo.record_audit(
            actor_id,
            audit_action,
            "document",
            str(document.id),
            {"ssg_page_id": page_id, "sha256_hash": sha256_hash},
        )
        await self._repo.commit()

        html_bytes = await client.get_page_content(page_id)
        if html_bytes is None:
            raise HTTPException(
                status_code=502,
                detail="Compiled preview artifact missing from static-sites-generator",
            )
        return html_bytes, page_id, sha256_hash

    async def list_documents(self, site_id: UUID) -> list[Document]:
        await self._require_site(site_id)
        return await self._repo.list_documents(site_id)

    async def get_document(self, document_id: UUID) -> Document:
        document = await self._repo.get_document(document_id)
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found")
        return document

    async def create_document(
        self, site_id: UUID, payload: DocumentCreate, actor: User
    ) -> Document:
        await self._require_site(site_id)
        fields = payload.model_dump(exclude_none=True)
        change_summary = fields.pop("change_summary", "Initial version")
        try:
            document = await self._repo.create_document(site_id=site_id, fields=fields)
            await self._repo.create_revision(
                document=document,
                version=1,
                author_id=actor.id,
                change_summary=change_summary,
            )
            await self._repo.record_audit(
                actor.id,
                "DOCUMENT_CREATE",
                "document",
                str(document.id),
                {"slug": document.slug, "site_id": str(site_id), "version": 1},
            )
            await self._repo.commit()
        except IntegrityError as exc:
            await self._repo.rollback()
            raise HTTPException(status_code=409, detail="Document slug already exists") from exc
        return document

    async def update_document(
        self, document_id: UUID, payload: DocumentUpdate, actor: User
    ) -> Document:
        document = await self.get_document(document_id)
        updates = payload.model_dump(exclude_unset=True, exclude_none=True)
        change_summary = updates.pop("change_summary", None)
        for field, value in updates.items():
            setattr(document, field, value)
        try:
            next_version = await self._repo.get_next_revision_version(document.id)
            await self._repo.create_revision(
                document=document,
                version=next_version,
                author_id=actor.id,
                change_summary=change_summary,
            )
            await self._repo.record_audit(
                actor.id,
                "DOCUMENT_UPDATE",
                "document",
                str(document.id),
                {"version": next_version, "updated_fields": sorted(updates)},
            )
            await self._repo.commit()
        except IntegrityError as exc:
            await self._repo.rollback()
            raise HTTPException(status_code=409, detail="Document slug already exists") from exc
        return document

    async def delete_document(self, document_id: UUID, actor: User) -> None:
        document = await self.get_document(document_id)
        slug = document.slug
        await self._repo.delete_document(document)
        await self._repo.record_audit(
            actor.id,
            "DOCUMENT_DELETE",
            "document",
            str(document_id),
            {"slug": slug},
        )
        await self._repo.commit()

    async def list_revisions(self, document_id: UUID) -> list[DocumentRevision]:
        await self.get_document(document_id)
        return await self._repo.list_revisions(document_id)

    async def build_ssg_snapshot(self, document_id: UUID) -> dict[str, Any]:
        document = await self.get_document(document_id)
        site = await self._require_site(document.site_id)
        return self._build_snapshot_payload(document, site)

    async def generate_preview(
        self, document_id: UUID, actor: User
    ) -> tuple[bytes, str, str]:
        document = await self.get_document(document_id)
        site = await self._require_site(document.site_id)
        return await self._compile_and_persist_preview(
            document, site, actor.id, "DOCUMENT_PREVIEW"
        )

    async def get_preview(
        self, document_id: UUID, actor: User
    ) -> tuple[bytes, str, str, bool]:
        document = await self.get_document(document_id)
        site = await self._require_site(document.site_id)
        client = self._require_ssg_client()

        if document.ssg_page_id:
            html_bytes = await client.get_page_content(document.ssg_page_id)
            if html_bytes is not None:
                return (
                    html_bytes,
                    document.ssg_page_id,
                    document.last_artifact_sha256 or "",
                    False,
                )

        html_bytes, page_id, sha256_hash = await self._compile_and_persist_preview(
            document, site, actor.id, "DOCUMENT_PREVIEW_AUTO_REGEN"
        )
        return html_bytes, page_id, sha256_hash, True
