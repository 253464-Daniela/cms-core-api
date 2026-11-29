from datetime import datetime, timezone

import httpx
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import decrypt_secret
from app.db.models import Deployment, Integration, Site

_SYNC_TIMEOUT = httpx.Timeout(3.5)


async def reconcile_building_sites(db: AsyncSession, sites: list[Site]) -> None:
    """Best-effort sync of 'building' GitHub Pages sites against GitHub Actions runs."""
    building = [
        s for s in sites if s.status == "building" and s.deploy_provider == "github_pages"
    ]
    if not building:
        return

    settings = get_settings()
    integ_res = await db.execute(
        select(Integration)
        .where(Integration.provider == "github")
        .order_by(desc(Integration.updated_at))
        .limit(1)
    )
    integration = integ_res.scalar_one_or_none()

    token = settings.github_token or ""
    default_owner = settings.github_owner or ""
    if integration is not None:
        if integration.encrypted_access_token:
            try:
                token = decrypt_secret(integration.encrypted_access_token)
            except ValueError:
                pass
        if isinstance(integration.integration_metadata, dict):
            meta_owner = str(integration.integration_metadata.get("owner", "")).strip()
            if meta_owner:
                default_owner = meta_owner

    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    changed = False
    async with httpx.AsyncClient(
        base_url="https://api.github.com", timeout=_SYNC_TIMEOUT, headers=headers
    ) as client:
        for site in building:
            if site.github_repo_full_name and "/" in site.github_repo_full_name:
                owner, repo = site.github_repo_full_name.split("/", 1)
            elif default_owner:
                owner, repo = default_owner, site.slug
            else:
                continue

            try:
                resp = await client.get(
                    f"/repos/{owner.strip()}/{repo.strip()}/actions/runs",
                    params={"per_page": 1},
                )
            except httpx.HTTPError:
                continue

            if resp.status_code != 200:
                continue

            runs = resp.json().get("workflow_runs") or []
            if not runs:
                continue

            latest = runs[0]
            if latest.get("status") != "completed":
                continue

            new_status = "live" if latest.get("conclusion") == "success" else "error"
            site.status = new_status
            run_id = latest.get("id")
            now = datetime.now(timezone.utc)

            dep_res = await db.execute(
                select(Deployment).where(
                    Deployment.site_id == site.id,
                    Deployment.status == "building",
                )
            )
            for dep in dep_res.scalars().all():
                dep.status = new_status
                dep.finished_at = now
                if run_id is not None and not dep.github_run_id:
                    dep.github_run_id = str(run_id)
            changed = True

    if changed:
        await db.commit()
