from uuid import UUID

from fastapi import APIRouter, Body, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import get_current_user, require_roles
from app.db.models import Deployment, Site, User
from app.db.session import get_db
from app.modules.publishing.adapters import SqlAlchemyPublishingRepository
from app.modules.publishing.github_adapter import GitHubPagesAdapter
from app.modules.publishing.ports import DeployAdapter
from app.modules.publishing.schemas import DeploymentResponse, PublishRequest
from app.modules.publishing.service import PublishingService
from app.modules.publishing.status_sync import reconcile_building_sites
from app.modules.publishing.webhook_adapter import WebhookExternalAdapter

router = APIRouter(tags=["publishing"])


def get_deploy_adapters(
    settings: Settings = Depends(get_settings),
) -> dict[str, DeployAdapter]:
    return {
        "github_pages": GitHubPagesAdapter(settings),
        "webhook": WebhookExternalAdapter(settings),
    }


def get_publishing_service(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    adapters: dict[str, DeployAdapter] = Depends(get_deploy_adapters),
) -> PublishingService:
    return PublishingService(SqlAlchemyPublishingRepository(db), settings, adapters)


@router.post("/sites/{site_id}/publish", response_model=DeploymentResponse)
async def publish_site(
    site_id: UUID,
    payload: PublishRequest | None = Body(default=None),
    service: PublishingService = Depends(get_publishing_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Deployment:
    return await service.publish_site(site_id, current_user, payload)


@router.post("/documents/{document_id}/publish", response_model=DeploymentResponse)
async def publish_document(
    document_id: UUID,
    payload: PublishRequest | None = Body(default=None),
    service: PublishingService = Depends(get_publishing_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Deployment:
    return await service.publish_document(document_id, current_user, payload)


@router.get("/sites/{site_id}/deployments", response_model=list[DeploymentResponse])
async def list_site_deployments(
    site_id: UUID,
    service: PublishingService = Depends(get_publishing_service),
    db: AsyncSession = Depends(get_db),
    _user: User = Depends(get_current_user),
) -> list[Deployment]:
    site = await db.get(Site, site_id)
    if site is not None:
        await reconcile_building_sites(db, [site])
    return await service.list_deployments(site_id)
