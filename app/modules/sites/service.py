from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.db.models import Site, User
from app.modules.sites.ports import SiteRepositoryPort
from app.modules.sites.schemas import SiteCreate, SiteUpdate


class SiteService:
    """Application service for site CRUD and audit logging."""

    def __init__(self, repo: SiteRepositoryPort) -> None:
        self._repo = repo

    async def list_sites(self) -> list[Site]:
        return await self._repo.list_sites()

    async def create_site(self, payload: SiteCreate, actor: User) -> Site:
        try:
            site = await self._repo.create_site(
                owner_id=actor.id,
                fields=payload.model_dump(exclude_none=True),
            )
            await self._repo.record_audit(
                actor.id,
                "SITE_CREATE",
                "site",
                str(site.id),
                {"slug": site.slug, "site_type": site.site_type},
            )
            await self._repo.commit()
        except IntegrityError as exc:
            await self._repo.rollback()
            raise HTTPException(status_code=409, detail="Site slug already exists") from exc
        return site

    async def get_site(self, site_id: UUID) -> Site:
        site = await self._repo.get_by_id(site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")
        return site

    async def update_site(
        self, site_id: UUID, payload: SiteUpdate, actor: User
    ) -> Site:
        site = await self.get_site(site_id)
        updates = payload.model_dump(exclude_unset=True, exclude_none=True)
        for field, value in updates.items():
            setattr(site, field, value)
        try:
            await self._repo.record_audit(
                actor.id,
                "SITE_UPDATE",
                "site",
                str(site.id),
                {"updated_fields": sorted(updates)},
            )
            await self._repo.commit()
        except IntegrityError as exc:
            await self._repo.rollback()
            raise HTTPException(status_code=409, detail="Site slug already exists") from exc
        return site

    async def delete_site(self, site_id: UUID, actor: User) -> None:
        site = await self.get_site(site_id)
        slug = site.slug
        await self._repo.delete_site(site)
        await self._repo.record_audit(
            actor.id,
            "SITE_DELETE",
            "site",
            str(site_id),
            {"slug": slug},
        )
        await self._repo.commit()
