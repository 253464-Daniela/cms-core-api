from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user, require_roles
from app.db.models import Site, User
from app.db.session import get_db
from app.modules.publishing.status_sync import reconcile_building_sites
from app.modules.sites.adapters import SqlAlchemySiteRepository
from app.modules.sites.schemas import SiteCreate, SiteResponse, SiteUpdate
from app.modules.sites.service import SiteService

router = APIRouter(prefix="/sites", tags=["sites"])


def _get_site_service(db: AsyncSession = Depends(get_db)) -> SiteService:
    return SiteService(SqlAlchemySiteRepository(db))


@router.get("", response_model=list[SiteResponse])
async def list_sites(
    service: SiteService = Depends(_get_site_service),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[Site]:
    sites = await service.list_sites()
    await reconcile_building_sites(db, sites)
    return sites


@router.post("", response_model=SiteResponse, status_code=201)
async def create_site(
    payload: SiteCreate,
    service: SiteService = Depends(_get_site_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Site:
    return await service.create_site(payload, current_user)


@router.get("/{site_id}", response_model=SiteResponse)
async def get_site(
    site_id: UUID,
    service: SiteService = Depends(_get_site_service),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> Site:
    site = await service.get_site(site_id)
    await reconcile_building_sites(db, [site])
    return site


@router.patch("/{site_id}", response_model=SiteResponse)
async def update_site(
    site_id: UUID,
    payload: SiteUpdate,
    service: SiteService = Depends(_get_site_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Site:
    return await service.update_site(site_id, payload, current_user)


@router.delete("/{site_id}", status_code=204)
async def delete_site(
    site_id: UUID,
    service: SiteService = Depends(_get_site_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Response:
    await service.delete_site(site_id, current_user)
    return Response(status_code=204)
