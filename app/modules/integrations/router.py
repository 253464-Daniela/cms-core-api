from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import require_roles
from app.db.models import User
from app.db.session import get_db
from app.modules.integrations.adapters import SqlAlchemyIntegrationRepository
from app.modules.integrations.schemas import (
    IntegrationCreate,
    IntegrationResponse,
    IntegrationUpdate,
)
from app.modules.integrations.service import IntegrationService

router = APIRouter(prefix="/integrations", tags=["integrations"])


def _get_integration_service(
    db: AsyncSession = Depends(get_db),
) -> IntegrationService:
    return IntegrationService(SqlAlchemyIntegrationRepository(db))


@router.get("", response_model=list[IntegrationResponse])
async def list_integrations(
    provider: str | None = Query(default=None),
    service: IntegrationService = Depends(_get_integration_service),
    _admin: User = Depends(require_roles("admin")),
) -> list[IntegrationResponse]:
    items = await service.list_integrations(provider=provider)
    return [IntegrationResponse.from_orm_safe(item) for item in items]


@router.post("", response_model=IntegrationResponse, status_code=201)
async def create_integration(
    payload: IntegrationCreate,
    service: IntegrationService = Depends(_get_integration_service),
    admin: User = Depends(require_roles("admin")),
) -> IntegrationResponse:
    created = await service.create_integration(payload, admin)
    return IntegrationResponse.from_orm_safe(created)


@router.get("/{integration_id}", response_model=IntegrationResponse)
async def get_integration(
    integration_id: UUID,
    service: IntegrationService = Depends(_get_integration_service),
    _admin: User = Depends(require_roles("admin")),
) -> IntegrationResponse:
    item = await service.get_integration(integration_id)
    return IntegrationResponse.from_orm_safe(item)


@router.patch("/{integration_id}", response_model=IntegrationResponse)
async def update_integration(
    integration_id: UUID,
    payload: IntegrationUpdate,
    service: IntegrationService = Depends(_get_integration_service),
    admin: User = Depends(require_roles("admin")),
) -> IntegrationResponse:
    updated = await service.update_integration(integration_id, payload, admin)
    return IntegrationResponse.from_orm_safe(updated)


@router.delete("/{integration_id}", status_code=204)
async def delete_integration(
    integration_id: UUID,
    service: IntegrationService = Depends(_get_integration_service),
    admin: User = Depends(require_roles("admin")),
) -> Response:
    await service.delete_integration(integration_id, admin)
    return Response(status_code=204)
