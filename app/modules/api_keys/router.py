from uuid import UUID

from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import require_roles
from app.db.models import ApiKey, Site, User
from app.db.session import get_db
from app.modules.api_keys.adapters import SqlAlchemyApiKeyRepository
from app.modules.api_keys.schemas import ApiKeyCreate, ApiKeyCreated, ApiKeyResponse
from app.modules.api_keys.service import ApiKeyService
from app.modules.sites.schemas import PublicSiteResponse

router = APIRouter(tags=["api_keys"])


def _get_api_key_service(db: AsyncSession = Depends(get_db)) -> ApiKeyService:
    return ApiKeyService(SqlAlchemyApiKeyRepository(db))


async def _require_sites_read(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    service: ApiKeyService = Depends(_get_api_key_service),
) -> ApiKey:
    return await service.authenticate_scope(x_api_key, "sites:read")


@router.post("/api-keys", response_model=ApiKeyCreated, status_code=201)
async def create_api_key(
    payload: ApiKeyCreate,
    service: ApiKeyService = Depends(_get_api_key_service),
    current_user: User = Depends(require_roles("admin")),
) -> ApiKeyCreated:
    return await service.create_api_key(payload, current_user)


@router.get("/api-keys", response_model=list[ApiKeyResponse])
async def list_api_keys(
    service: ApiKeyService = Depends(_get_api_key_service),
    _admin: User = Depends(require_roles("admin")),
) -> list[ApiKey]:
    return await service.list_api_keys()


@router.post("/api-keys/{key_id}/revoke", response_model=ApiKeyResponse)
async def revoke_api_key(
    key_id: UUID,
    service: ApiKeyService = Depends(_get_api_key_service),
    admin: User = Depends(require_roles("admin")),
) -> ApiKey:
    return await service.revoke_api_key(key_id, admin)


@router.get("/public/sites", response_model=list[PublicSiteResponse])
async def public_sites(
    service: ApiKeyService = Depends(_get_api_key_service),
    _api_key: ApiKey = Depends(_require_sites_read),
) -> list[Site]:
    return await service.list_public_sites()
