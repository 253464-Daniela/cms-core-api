from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import require_roles
from app.db.models import User
from app.db.session import get_db
from app.modules.integrations.adapters import SqlAlchemyIntegrationRepository
from app.modules.integrations.google_oauth import GoogleOAuthClient
from app.modules.integrations.ports import GoogleOAuthPort
from app.modules.integrations.schemas import (
    GoogleAuthorizeResponse,
    GoogleCallbackRequest,
    GoogleSiteBindingRequest,
    IntegrationCreate,
    IntegrationResponse,
    IntegrationUpdate,
)
from app.modules.integrations.service import IntegrationService
from app.modules.sites.schemas import SiteResponse

router = APIRouter(prefix="/integrations", tags=["integrations"])


def get_google_oauth_client(
    settings: Settings = Depends(get_settings),
) -> GoogleOAuthPort:
    return GoogleOAuthClient(settings)


def _get_integration_service(
    db: AsyncSession = Depends(get_db),
    google_oauth: GoogleOAuthPort = Depends(get_google_oauth_client),
) -> IntegrationService:
    return IntegrationService(SqlAlchemyIntegrationRepository(db), google_oauth)


@router.get("/google/authorize", response_model=GoogleAuthorizeResponse)
async def google_authorize(
    state: str | None = Query(default=None),
    service: IntegrationService = Depends(_get_integration_service),
    admin: User = Depends(require_roles("admin")),
) -> GoogleAuthorizeResponse:
    authorization_url, resolved_state = await service.start_google_oauth(
        admin, state=state
    )
    return GoogleAuthorizeResponse(
        authorization_url=authorization_url, state=resolved_state
    )


@router.get("/google/callback", response_model=IntegrationResponse)
async def google_callback_get(
    code: str = Query(...),
    service: IntegrationService = Depends(_get_integration_service),
    admin: User = Depends(require_roles("admin")),
) -> IntegrationResponse:
    item = await service.complete_google_oauth(code, admin)
    return IntegrationResponse.from_orm_safe(item)


@router.post("/google/callback", response_model=IntegrationResponse)
async def google_callback_post(
    payload: GoogleCallbackRequest,
    service: IntegrationService = Depends(_get_integration_service),
    admin: User = Depends(require_roles("admin")),
) -> IntegrationResponse:
    item = await service.complete_google_oauth(payload.code, admin)
    return IntegrationResponse.from_orm_safe(item)


@router.delete("/google", status_code=204)
async def revoke_google(
    service: IntegrationService = Depends(_get_integration_service),
    admin: User = Depends(require_roles("admin")),
) -> Response:
    await service.revoke_google_oauth(admin)
    return Response(status_code=204)


@router.post("/google/sites/{site_id}", response_model=SiteResponse)
async def bind_google_site(
    site_id: UUID,
    payload: GoogleSiteBindingRequest,
    service: IntegrationService = Depends(_get_integration_service),
    admin: User = Depends(require_roles("admin")),
):
    return await service.bind_google_to_site(site_id, payload, admin)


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
