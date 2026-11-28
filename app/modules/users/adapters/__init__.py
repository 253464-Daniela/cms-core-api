from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_audit_event
from app.db.models import AuditLog, User


class SqlAlchemyUserRepository:
    """SQLAlchemy adapter for user administration."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def list_users(self) -> list[User]:
        result = await self._db.execute(select(User).order_by(User.created_at))
        return list(result.scalars().all())

    async def list_audit_logs(self, limit: int = 100) -> list[AuditLog]:
        result = await self._db.execute(
            select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
        )
        return list(result.scalars().all())

    async def get_by_id(self, user_id: UUID) -> User | None:
        return await self._db.get(User, user_id)

    async def get_by_email(self, email: str) -> User | None:
        result = await self._db.execute(select(User).where(User.email == email))
        return result.scalar_one_or_none()

    async def create_user(
        self,
        *,
        email: str,
        full_name: str,
        password_hash: str,
        role: str,
    ) -> User:
        user = User(
            id=uuid4(),
            email=email,
            full_name=full_name,
            password_hash=password_hash,
            role=role,
            is_active=True,
        )
        self._db.add(user)
        await self._db.flush()
        return user

    async def record_audit(
        self,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        await log_audit_event(self._db, actor_id, action, resource_type, resource_id, details)

    async def commit(self) -> None:
        await self._db.commit()

    async def rollback(self) -> None:
        await self._db.rollback()
