from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.modules.auth.adapters import SqlAlchemyAuthRepository
from app.modules.auth.schemas import (
    LoginRequest,
    RefreshRequest,
    RefreshedTokenResponse,
    RegisterRequest,
    TokenResponse,
    UserPublic,
)
from app.modules.auth.service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


def _get_auth_service(db: AsyncSession = Depends(get_db)) -> AuthService:
    return AuthService(SqlAlchemyAuthRepository(db))


@router.post("/register", response_model=UserPublic, status_code=201)
async def register(
    payload: RegisterRequest, service: AuthService = Depends(_get_auth_service)
) -> User:
    return await service.register(payload)


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest, service: AuthService = Depends(_get_auth_service)
) -> TokenResponse:
    return await service.login(payload)


@router.post("/refresh", response_model=RefreshedTokenResponse)
async def refresh(
    payload: RefreshRequest, service: AuthService = Depends(_get_auth_service)
) -> RefreshedTokenResponse:
    return service.refresh(payload.refresh_token)


@router.get("/me", response_model=UserPublic)
async def me(current_user: User = Depends(get_current_user)) -> User:
    return current_user
