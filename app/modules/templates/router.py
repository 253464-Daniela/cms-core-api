from uuid import UUID

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user, require_roles
from app.db.models import Template, User
from app.db.session import get_db
from app.modules.templates.adapters import SqlAlchemyTemplateRepository
from app.modules.templates.schemas import TemplateCreate, TemplateResponse, TemplateUpdate
from app.modules.templates.service import TemplateService

router = APIRouter(prefix="/templates", tags=["templates"])


def _get_template_service(db: AsyncSession = Depends(get_db)) -> TemplateService:
    return TemplateService(SqlAlchemyTemplateRepository(db))


@router.get("", response_model=list[TemplateResponse])
async def list_templates(
    service: TemplateService = Depends(_get_template_service),
    _user: User = Depends(get_current_user),
) -> list[Template]:
    return await service.list_templates()


@router.post("", response_model=TemplateResponse, status_code=201)
async def create_template(
    payload: TemplateCreate,
    service: TemplateService = Depends(_get_template_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Template:
    return await service.create_template(payload, current_user)


@router.get("/{template_id}", response_model=TemplateResponse)
async def get_template(
    template_id: UUID,
    service: TemplateService = Depends(_get_template_service),
    _user: User = Depends(get_current_user),
) -> Template:
    return await service.get_template(template_id)


@router.patch("/{template_id}", response_model=TemplateResponse)
async def update_template(
    template_id: UUID,
    payload: TemplateUpdate,
    service: TemplateService = Depends(_get_template_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Template:
    return await service.update_template(template_id, payload, current_user)


@router.delete("/{template_id}", status_code=204)
async def delete_template(
    template_id: UUID,
    service: TemplateService = Depends(_get_template_service),
    current_user: User = Depends(require_roles("admin", "editor")),
) -> Response:
    await service.delete_template(template_id, current_user)
    return Response(status_code=204)
