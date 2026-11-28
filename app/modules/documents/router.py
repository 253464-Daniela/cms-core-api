from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import get_current_user, require_roles
from app.db.models import Document, DocumentRevision, User
from app.db.session import get_db
from app.modules.documents.adapters import SqlAlchemyDocumentRepository
from app.modules.documents.schemas import (
    DocumentCreate,
    DocumentResponse,
    DocumentRevisionResponse,
    DocumentUpdate,
    SSGSnapshotResponse,
)
from app.modules.documents.service import DocumentService
from app.modules.publishing.ports import SsgClientPort
from app.modules.publishing.ssg_client import HttpxSsgClient

router = APIRouter(tags=["documents"])


def get_ssg_client(settings: Settings = Depends(get_settings)) -> SsgClientPort:
    return HttpxSsgClient(settings)


def _get_document_service(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    ssg_client: SsgClientPort = Depends(get_ssg_client),
) -> DocumentService:
    return DocumentService(SqlAlchemyDocumentRepository(db), settings, ssg_client)


@router.get("/sites/{site_id}/documents", response_model=list[DocumentResponse])
async def list_documents(
    site_id: UUID,
    service: DocumentService = Depends(_get_document_service),
    _user: User = Depends(get_current_user),
) -> list[Document]:
    return await service.list_documents(site_id)


@router.post(
    "/sites/{site_id}/documents", response_model=DocumentResponse, status_code=201
)
async def create_document(
    site_id: UUID,
    payload: DocumentCreate,
    service: DocumentService = Depends(_get_document_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Document:
    return await service.create_document(site_id, payload, current_user)


@router.get("/documents/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: UUID,
    service: DocumentService = Depends(_get_document_service),
    _user: User = Depends(get_current_user),
) -> Document:
    return await service.get_document(document_id)


@router.patch("/documents/{document_id}", response_model=DocumentResponse)
@router.put("/documents/{document_id}", response_model=DocumentResponse)
async def update_document(
    document_id: UUID,
    payload: DocumentUpdate,
    service: DocumentService = Depends(_get_document_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Document:
    return await service.update_document(document_id, payload, current_user)


@router.delete("/documents/{document_id}", status_code=204)
async def delete_document(
    document_id: UUID,
    service: DocumentService = Depends(_get_document_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Response:
    await service.delete_document(document_id, current_user)
    return Response(status_code=204)


@router.get(
    "/documents/{document_id}/revisions",
    response_model=list[DocumentRevisionResponse],
)
async def list_document_revisions(
    document_id: UUID,
    service: DocumentService = Depends(_get_document_service),
    _user: User = Depends(get_current_user),
) -> list[DocumentRevision]:
    return await service.list_revisions(document_id)


@router.get("/documents/{document_id}/ssg-snapshot", response_model=SSGSnapshotResponse)
async def get_ssg_snapshot(
    document_id: UUID,
    service: DocumentService = Depends(_get_document_service),
    _user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return await service.build_ssg_snapshot(document_id)


@router.post("/documents/{document_id}/preview", response_class=HTMLResponse)
async def preview_document(
    document_id: UUID,
    service: DocumentService = Depends(_get_document_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Response:
    html_bytes, page_id, sha256_hash = await service.generate_preview(
        document_id, current_user
    )
    return Response(
        content=html_bytes,
        media_type="text/html",
        headers={
            "X-SSG-Page-Id": page_id,
            "X-Artifact-SHA256": sha256_hash,
        },
    )


@router.get("/documents/{document_id}/preview", response_class=HTMLResponse)
@router.get("/documents/{document_id}/preview-html", response_class=HTMLResponse)
async def get_document_preview(
    document_id: UUID,
    service: DocumentService = Depends(_get_document_service),
    current_user: User = Depends(get_current_user),
) -> Response:
    html_bytes, page_id, sha256_hash, auto_regenerated = await service.get_preview(
        document_id, current_user
    )
    return Response(
        content=html_bytes,
        media_type="text/html",
        headers={
            "X-SSG-Page-Id": page_id,
            "X-Artifact-SHA256": sha256_hash,
            "X-Auto-Regenerated": str(auto_regenerated).lower(),
        },
    )
