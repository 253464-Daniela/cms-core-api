from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import log_audit_event
from app.core.config import Settings, get_settings
from app.core.security import hash_password
from app.db.models import User
from app.db.session import AsyncSessionLocal, init_db
from app.modules import (
    analytics,
    api_keys,
    auth,
    documents,
    integrations,
    publishing,
    sites,
    system,
    templates,
    users,
)


async def seed_admin(db: AsyncSession) -> None:
    settings = get_settings()
    if not settings.seed_admin_email or not settings.seed_admin_password:
        return
    result = await db.execute(
        select(User).where(User.email == settings.seed_admin_email)
    )
    if result.scalar_one_or_none() is not None:
        return

    admin = User(
        id=uuid4(),
        email=settings.seed_admin_email,
        full_name=settings.seed_admin_full_name,
        password_hash=hash_password(settings.seed_admin_password),
        role="admin",
        is_active=True,
    )
    db.add(admin)
    await db.flush()
    await log_audit_event(
        db, admin.id, "ADMIN_SEED", "user", str(admin.id), {"email": admin.email}
    )
    await db.commit()


def create_app(settings: Settings | None = None) -> FastAPI:
    active_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        await init_db()
        if active_settings.seed_admin_email and active_settings.seed_admin_password:
            async with AsyncSessionLocal() as db:
                await seed_admin(db)
        yield

    application = FastAPI(title="cms-core-api", lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-API-Key"],
    )

    @application.get("/health")
    async def health() -> dict[str, str]:
        return {
            "status": "ok",
            "service": "cms-core-api",
            "env": active_settings.app_env,
        }

    application.include_router(auth.router, prefix="/api/v1")
    application.include_router(users.router, prefix="/api/v1")
    application.include_router(users.audit_router, prefix="/api/v1")
    application.include_router(sites.router, prefix="/api/v1")
    application.include_router(templates.router, prefix="/api/v1")
    application.include_router(documents.router, prefix="/api/v1")
    application.include_router(api_keys.router, prefix="/api/v1")
    application.include_router(integrations.router, prefix="/api/v1")
    application.include_router(publishing.router, prefix="/api/v1")
    application.include_router(publishing.webhook_router, prefix="/api/v1")
    application.include_router(analytics.router, prefix="/api/v1")
    application.include_router(system.router, prefix="/api/v1")
    return application


app = create_app()
