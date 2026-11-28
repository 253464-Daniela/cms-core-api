from typing import Any, Protocol
from uuid import UUID

from app.db.models import AuditLog, User


class UserRepositoryPort(Protocol):
    async def list_users(self) -> list[User]: ...

    async def list_audit_logs(self, limit: int = 100) -> list[AuditLog]: ...

    async def get_by_id(self, user_id: UUID) -> User | None: ...

    async def get_by_email(self, email: str) -> User | None: ...

    async def create_user(
        self,
        *,
        email: str,
        full_name: str,
        password_hash: str,
        role: str,
    ) -> User: ...

    async def record_audit(
        self,
        actor_id: UUID | None,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...
