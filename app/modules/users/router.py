from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import require_roles
from app.db.models import User
from app.db.session import get_db
from app.modules.users.adapters import SqlAlchemyUserRepository
from app.modules.users.schemas import RoleUpdate, UserCreate, UserResponse
from app.modules.users.service import UserService

router = APIRouter(prefix="/users", tags=["users"])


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
