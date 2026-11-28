from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.core.security import hash_password
from app.db.models import AuditLog, User
from app.modules.users.ports import UserRepositoryPort
from app.modules.users.schemas import RoleUpdate, UserCreate


class UserService:
    """Application service for admin user and role management."""

    def __init__(self, repo: UserRepositoryPort) -> None:
        self._repo = repo

    async def list_users(self) -> list[User]:
        return await self._repo.list_users()

    async def list_audit_logs(self, limit: int = 100) -> list[AuditLog]:
        bounded_limit = max(1, min(limit, 200))
        return await self._repo.list_audit_logs(limit=bounded_limit)

    async def create_user(self, payload: UserCreate, actor: User) -> User:
        if await self._repo.get_by_email(payload.email) is not None:
            raise HTTPException(status_code=409, detail="Email already registered")

        try:
            user = await self._repo.create_user(
                email=payload.email,
                full_name=payload.full_name,
                password_hash=hash_password(payload.password),
                role=payload.role,
            )
            await self._repo.record_audit(
                actor.id,
                "USER_CREATE",
                "user",
                str(user.id),
                {"email": user.email, "role": user.role},
            )
            await self._repo.commit()
        except IntegrityError as exc:
            await self._repo.rollback()
            raise HTTPException(status_code=409, detail="Email already registered") from exc
        return user

    async def update_role(
        self, user_id: UUID, payload: RoleUpdate, actor: User
    ) -> User:
        user = await self._repo.get_by_id(user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")
        previous_role = user.role
        user.role = payload.role
        await self._repo.record_audit(
            actor.id,
            "USER_ROLE_UPDATE",
            "user",
            str(user.id),
            {"from_role": previous_role, "to_role": payload.role},
        )
        await self._repo.commit()
        return user
