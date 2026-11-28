from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import require_roles
from app.db.models import AuditLog, User
from app.db.session import get_db
from app.modules.users.adapters import SqlAlchemyUserRepository
from app.modules.users.schemas import (
    AuditLogResponse,
    RoleUpdate,
    UserCreate,
    UserResponse,
)
from app.modules.users.service import UserService

router = APIRouter(prefix="/users", tags=["users"])
audit_router = APIRouter(prefix="/audit-logs", tags=["users"])


def _get_user_service(db: AsyncSession = Depends(get_db)) -> UserService:
    return UserService(SqlAlchemyUserRepository(db))


@router.get("", response_model=list[UserResponse])
async def list_users(
    service: UserService = Depends(_get_user_service),
    _admin: User = Depends(require_roles("admin")),
) -> list[User]:
    return await service.list_users()


@router.post("", response_model=UserResponse, status_code=201)
async def create_user(
    payload: UserCreate,
    service: UserService = Depends(_get_user_service),
    admin: User = Depends(require_roles("admin")),
) -> User:
    return await service.create_user(payload, admin)


@router.patch("/{user_id}/role", response_model=UserResponse)
async def update_user_role(
    user_id: UUID,
    payload: RoleUpdate,
    service: UserService = Depends(_get_user_service),
    admin: User = Depends(require_roles("admin")),
) -> User:
    return await service.update_role(user_id, payload, admin)


@audit_router.get("", response_model=list[AuditLogResponse])
async def list_audit_logs(
    limit: int = Query(default=100, ge=1, le=200),
    service: UserService = Depends(_get_user_service),
    _admin: User = Depends(require_roles("admin")),
) -> list[AuditLog]:
    return await service.list_audit_logs(limit=limit)
