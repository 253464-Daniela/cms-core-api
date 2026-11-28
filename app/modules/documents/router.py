from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Response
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

router = APIRouter(tags=["documents"])


def _get_document_service(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DocumentService:
    return DocumentService(SqlAlchemyDocumentRepository(db), settings)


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
