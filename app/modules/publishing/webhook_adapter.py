import json

import httpx
from fastapi import HTTPException

from app.core.config import Settings
from app.core.crypto import decrypt_secret, hmac_sha256
from app.modules.publishing.ports import DeployContext, DeployResult
from app.modules.publishing.serializers import (
    serialize_blog_post_markdown,
    serialize_landing_content_json,
)

_WEBHOOK_TIMEOUT = httpx.Timeout(45.0)


class WebhookExternalAdapter:
    """DeployAdapter for external webhook targets signed with HMAC-SHA256."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._transport = transport or httpx.AsyncHTTPTransport(retries=1)

    def _resolve_endpoint_and_secret(
        self, context: DeployContext
    ) -> tuple[str, str]:
        endpoint_url: str | None = None
        secret: str | None = None

        if context.integration is not None:
            meta = context.integration.integration_metadata or {}
            if isinstance(meta, dict):
                endpoint_url = meta.get("endpoint_url") or meta.get("url")
            if context.integration.encrypted_access_token:
                try:
                    secret = decrypt_secret(
                        context.integration.encrypted_access_token
                    )
                except ValueError as exc:
                    raise HTTPException(
                        status_code=500,
                        detail="Stored webhook secret could not be decrypted",
                    ) from exc

        if not endpoint_url and context.deploy_target is not None:
            endpoint_url = context.deploy_target.endpoint_url
            if not secret and context.deploy_target.encrypted_credentials:
                try:
                    secret = decrypt_secret(
                        context.deploy_target.encrypted_credentials
                    )
                except ValueError as exc:
                    raise HTTPException(
                        status_code=500,
                        detail="Stored deploy target secret could not be decrypted",
                    ) from exc

        if not endpoint_url:
            endpoint_url = context.site.live_url
        if not endpoint_url:
            raise HTTPException(
                status_code=400,
                detail="External webhook endpoint_url is not configured",
            )
        resolved_secret = secret or self._settings.github_webhook_secret or ""
        if not resolved_secret:
            raise HTTPException(
                status_code=400,
                detail="External webhook signing secret is not configured",
            )
        return str(endpoint_url), resolved_secret

    async def deploy(self, context: DeployContext) -> DeployResult:
        endpoint_url, secret = self._resolve_endpoint_and_secret(context)

        serialized_content = (
            serialize_blog_post_markdown(context.document)
            if context.site.site_type == "blog"
            else serialize_landing_content_json(
                context.document, context.site, context.snapshot
            )
        )
        payload = {
            "deployment_id": str(context.deployment_id),
            "site_id": str(context.site.id),
            "site_slug": context.site.slug,
            "site_type": context.site.site_type,
            "document_id": str(context.document.id),
            "slug": context.document.slug,
            "content": serialized_content,
            "snapshot": context.snapshot,
        }
        raw_body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
        signature = f"sha256={hmac_sha256(raw_body, secret)}"

        async with httpx.AsyncClient(
            timeout=_WEBHOOK_TIMEOUT, transport=self._transport
        ) as client:
            try:
                response = await client.post(
                    endpoint_url,
                    content=raw_body.encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-Hub-Signature-256": signature,
                    },
                )
            except httpx.HTTPError as exc:
                raise HTTPException(
                    status_code=502,
                    detail="External webhook destination unreachable",
                ) from exc

        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail=f"External webhook returned {response.status_code}",
            )

        resp_data: dict[str, object] = {}
        try:
            parsed = response.json()
            if isinstance(parsed, dict):
                resp_data = parsed
        except ValueError:
            pass

        return DeployResult(
            provider="webhook",
            status=str(resp_data.get("status") or "live"),
            commit_sha=(
                str(resp_data["commit_sha"]) if resp_data.get("commit_sha") else None
            ),
            deploy_url=str(resp_data.get("live_url") or endpoint_url),
            log_summary=f"Delivered signed payload to {endpoint_url} ({response.status_code})",
        )
