from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.db.models import User
from app.modules.auth.ports import AuthRepositoryPort
from app.modules.auth.schemas import (
    LoginRequest,
    RefreshedTokenResponse,
    RegisterRequest,
    TokenResponse,
)


class AuthService:
    """Application service handling registration, login, and token refresh."""

    def __init__(self, repo: AuthRepositoryPort) -> None:
        self._repo = repo

    async def register(self, payload: RegisterRequest) -> User:
        existing = await self._repo.get_by_email(payload.email)
        if existing is not None:
            raise HTTPException(status_code=409, detail="Email already registered")

        try:
            user = await self._repo.create_user(
                email=payload.email,
                full_name=payload.full_name,
                password_hash=hash_password(payload.password),
                role="viewer",
            )
            await self._repo.record_audit(
                user.id,
                "AUTH_REGISTER",
                "user",
                str(user.id),
                {"email": user.email, "role": user.role},
            )
            await self._repo.commit()
        except IntegrityError as exc:
            await self._repo.rollback()
            raise HTTPException(status_code=409, detail="Email already registered") from exc
        return user

    async def login(self, payload: LoginRequest) -> TokenResponse:
        user = await self._repo.get_by_email(payload.email)
        if (
            user is None
            or not user.is_active
            or not verify_password(payload.password, user.password_hash)
        ):
            raise HTTPException(status_code=401, detail="Invalid credentials")

        await self._repo.record_audit(
            user.id, "AUTH_LOGIN", "user", str(user.id), {"email": user.email}
        )
        await self._repo.commit()
        return TokenResponse(
            access_token=create_access_token(str(user.id), user.role),
            refresh_token=create_refresh_token(str(user.id), user.role),
        )

    def refresh(self, refresh_token: str) -> RefreshedTokenResponse:
        claims = decode_token(refresh_token, "refresh")
        subject = str(claims.get("sub") or "")
        role = str(claims.get("role") or "")
        if not subject or not role:
            raise HTTPException(status_code=401, detail="Invalid refresh token")
        return RefreshedTokenResponse(access_token=create_access_token(subject, role))
