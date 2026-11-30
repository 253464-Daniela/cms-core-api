import asyncio
import base64

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.core.crypto import decrypt_secret
from app.modules.publishing.ports import DeployContext, DeployResult
from app.modules.publishing.serializers import (
    serialize_blog_post_markdown,
    serialize_landing_content_json,
)

_GH_TIMEOUT = httpx.Timeout(45.0)


class GitHubPagesAdapter:
    """DeployAdapter for GitHub REST API repository provisioning, content commit, and Pages."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport or httpx.AsyncHTTPTransport(retries=1)

    def _resolve_token(self, context: DeployContext) -> str:
        if (
            context.integration is not None
            and context.integration.provider == "github"
            and context.integration.encrypted_access_token
        ):
            try:
                return decrypt_secret(context.integration.encrypted_access_token)
            except ValueError as exc:
                raise HTTPException(
                    status_code=500, detail="Stored GitHub token could not be decrypted"
                ) from exc
        if self._settings.github_token:
            return self._settings.github_token
        raise HTTPException(
            status_code=400, detail="GitHub integration token is not configured"
        )

    def _resolve_repo_parts(self, context: DeployContext) -> tuple[str, str]:
        full_name = context.site.github_repo_full_name
        if full_name and "/" in full_name:
            owner, repo = full_name.split("/", 1)
            return owner.strip(), repo.strip()

        # Prioridad: 1. metadata de integración guardada por el usuario en la UI
        #            2. variable de entorno GITHUB_OWNER
        #            3. fallback "cms-sites"
        owner = ""
        if context.integration is not None and isinstance(context.integration.integration_metadata, dict):
            owner = str(context.integration.integration_metadata.get("owner", "")).strip()

        if not owner:
            owner = self._settings.github_owner or "cms-sites"

        repo = context.site.slug
        return owner, repo

    def _client(self, token: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url="https://api.github.com",
            timeout=_GH_TIMEOUT,
            transport=self._transport,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    async def _ensure_repository(
        self,
        client: httpx.AsyncClient,
        owner: str,
        repo: str,
        context: DeployContext,
    ) -> None:
        check = await client.get(f"/repos/{owner}/{repo}")
        if check.status_code == 200:
            return
        if check.status_code != 404:
            raise HTTPException(
                status_code=502,
                detail=f"GitHub repository lookup failed ({check.status_code})",
            )

        template_repo = context.site.template_repo or (
            self._settings.github_template_blog
            if context.site.site_type == "blog"
            else self._settings.github_template_landing
        )
        if template_repo == "astro-blog":
            template_repo = self._settings.github_template_blog
        elif template_repo == "astro-landing":
            template_repo = self._settings.github_template_landing

        if template_repo:
            tmpl_owner, tmpl_name = (
                template_repo.split("/", 1)
                if "/" in template_repo
                else (owner, template_repo)
            )
            gen = await client.post(
                f"/repos/{tmpl_owner}/{tmpl_name}/generate",
                json={
                    "owner": owner,
                    "name": repo,
                    "private": False,
                    "description": f"Static site {context.site.name} managed by InkStack CMS",
                },
            )
            if gen.status_code in (200, 201):
                await asyncio.sleep(2.0)
                return

        created = await client.post(
            "/user/repos",
            json={
                "name": repo,
                "private": False,
                "auto_init": True,
                "description": f"Static site {context.site.name} managed by InkStack CMS",
            },
        )
        if created.status_code not in (200, 201):
            raise HTTPException(
                status_code=502,
                detail=f"GitHub repository creation failed ({created.status_code})",
            )

    async def _ensure_pages_enabled(
        self, client: httpx.AsyncClient, owner: str, repo: str, branch: str
    ) -> None:
        pages_resp = await client.get(f"/repos/{owner}/{repo}/pages")
        if pages_resp.status_code == 200:
            return
        enable = await client.post(
            f"/repos/{owner}/{repo}/pages",
            json={"build_type": "workflow", "source": {"branch": branch, "path": "/"}},
        )
        if enable.status_code not in (200, 201, 204, 409):
            raise HTTPException(
                status_code=502,
                detail=f"GitHub Pages activation failed ({enable.status_code})",
            )

    async def _sync_actions_variables(
        self,
        client: httpx.AsyncClient,
        owner: str,
        repo: str,
        context: DeployContext,
    ) -> None:
        """Best-effort sync of PUBLIC_* GitHub Actions repository variables for Astro build."""
        variables: dict[str, str] = {
            "PUBLIC_SITE_SLUG": context.site.metrics_site_slug or context.site.slug,
        }
        metrics_url = (self._settings.metrics_base_url or "").strip().rstrip("/")
        if metrics_url:
            variables["PUBLIC_METRICS_URL"] = metrics_url
        ga4_id = (context.site.ga4_measurement_id or "").strip()
        if ga4_id:
            variables["PUBLIC_GA4_ID"] = ga4_id
        if context.site.metrics_beacon_key_enc:
            try:
                beacon_key = decrypt_secret(context.site.metrics_beacon_key_enc).strip()
                if beacon_key:
                    variables["PUBLIC_BEACON_KEY"] = beacon_key
            except ValueError:
                pass

        for name, value in variables.items():
            try:
                patch_resp = await client.patch(
                    f"/repos/{owner}/{repo}/actions/variables/{name}",
                    json={"name": name, "value": value},
                )
                if patch_resp.status_code == 404:
                    await client.post(
                        f"/repos/{owner}/{repo}/actions/variables",
                        json={"name": name, "value": value},
                    )
            except httpx.HTTPError:
                continue

    async def deploy(self, context: DeployContext) -> DeployResult:
        token = self._resolve_token(context)
        owner, repo = self._resolve_repo_parts(context)
        branch = context.site.github_branch or "main"

        if context.site.site_type == "blog":
            file_path = f"src/content/posts/{context.document.slug}.md"
            raw_content = serialize_blog_post_markdown(context.document)
        else:
            file_path = "src/data/content.json"
            raw_content = serialize_landing_content_json(
                context.document, context.site, context.snapshot
            )

        encoded_content = base64.b64encode(raw_content.encode("utf-8")).decode("ascii")

        async with self._client(token) as client:
            try:
                await self._ensure_repository(client, owner, repo, context)
                await self._ensure_pages_enabled(client, owner, repo, branch)
                await self._sync_actions_variables(client, owner, repo, context)

                if context.theme_css:
                    theme_encoded = base64.b64encode(
                        context.theme_css.encode("utf-8")
                    ).decode("ascii")
                    theme_existing = await client.get(
                        f"/repos/{owner}/{repo}/contents/src/styles/theme.css",
                        params={"ref": branch},
                    )
                    theme_payload: dict[str, object] = {
                        "message": f"chore(cms): sync theme.css [skip ci] [deployment {context.deployment_id}]",
                        "content": theme_encoded,
                        "branch": branch,
                    }
                    if theme_existing.status_code == 200:
                        theme_sha = theme_existing.json().get("sha")
                        if theme_sha:
                            theme_payload["sha"] = theme_sha
                    await client.put(
                        f"/repos/{owner}/{repo}/contents/src/styles/theme.css",
                        json=theme_payload,
                    )

                existing_sha: str | None = None
                existing = await client.get(
                    f"/repos/{owner}/{repo}/contents/{file_path}",
                    params={"ref": branch},
                )
                if existing.status_code == 200:
                    existing_sha = existing.json().get("sha")

                commit_payload: dict[str, object] = {
                    "message": f"chore(cms): publish {context.document.slug} [deployment {context.deployment_id}]",
                    "content": encoded_content,
                    "branch": branch,
                }
                if existing_sha:
                    commit_payload["sha"] = existing_sha

                put_resp = await client.put(
                    f"/repos/{owner}/{repo}/contents/{file_path}",
                    json=commit_payload,
                )
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502, detail="GitHub API unreachable during deploy"
                ) from exc

        if put_resp.status_code not in (200, 201):
            raise HTTPException(
                status_code=502,
                detail=f"GitHub Contents commit failed ({put_resp.status_code})",
            )

        commit_data = put_resp.json().get("commit") or {}
        commit_sha = commit_data.get("sha")
        live_url = context.site.live_url or f"https://{owner}.github.io/{repo}/"
        context.site.github_repo_full_name = f"{owner}/{repo}"

        return DeployResult(
            provider="github_pages",
            status="building",
            commit_sha=commit_sha,
            deploy_url=live_url,
            log_summary=f"Committed {file_path} to {owner}/{repo}@{branch}",
        )
