import hmac
import json
from datetime import datetime, timezone
from uuid import UUID

from fastapi import HTTPException
from pydantic import ValidationError

from app.core.config import Settings
from app.core.crypto import decrypt_secret, encrypt_secret, hmac_sha256
from app.db.models import Deployment, Document, Site, User
from app.modules.analytics.metrics_proxy import HttpxMetricsClient
from app.modules.documents.mapper import map_document_to_ssg_snapshot
from app.modules.publishing.ports import (
    DeployAdapter,
    DeployContext,
    PublishingRepositoryPort,
)
from app.modules.publishing.schemas import GitHubWebhookPayload, PublishRequest
from app.modules.publishing.serializers import serialize_theme_css


class PublishingService:
    """Application service orchestrating site/document publishing and HMAC webhooks."""

    def __init__(
        self,
        repo: PublishingRepositoryPort,
        settings: Settings,
        adapters: dict[str, DeployAdapter],
    ) -> None:
        self._repo = repo
        self._settings = settings
        self._adapters = adapters

    def _select_adapter(self, provider: str) -> tuple[str, DeployAdapter]:
        normalized = provider.strip().lower()
        if normalized in ("webhook", "external_webhook"):
            adapter = self._adapters.get("webhook")
            if adapter is not None:
                return "webhook", adapter
        adapter = self._adapters.get(normalized)
        if adapter is None:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported deploy provider '{provider}'",
            )
        return normalized, adapter

    async def _publish_site_and_document(
        self,
        site: Site,
        document: Document,
        actor: User,
        payload: PublishRequest,
    ) -> Deployment:
        if document.site_id != site.id:
            raise HTTPException(
                status_code=400,
                detail="Document does not belong to the target site",
            )
        if not document.slug:
            raise HTTPException(
                status_code=400, detail="Document slug is required before publishing"
            )

        provider_key, adapter = self._select_adapter(site.deploy_provider)
        integration_provider = "github" if provider_key == "github_pages" else "webhook"
        integration = await self._repo.get_latest_integration(integration_provider)
        deploy_target = (
            await self._repo.get_deploy_target(site.deploy_target_id)
            if site.deploy_target_id
            else None
        )

        # Synchronize a revision snapshot prior to dispatching deployment
        next_version = await self._repo.get_next_revision_version(document.id)
        await self._repo.create_revision(
            document=document,
            version=next_version,
            author_id=actor.id,
            change_summary=payload.change_summary or f"Publish v{next_version}",
        )

        beacon_key = ""
        if site.metrics_beacon_key_enc:
            try:
                beacon_key = decrypt_secret(site.metrics_beacon_key_enc)
            except ValueError:
                beacon_key = ""
        if not beacon_key:
            metrics_slug = site.metrics_site_slug or site.slug
            provisioned_key = await HttpxMetricsClient(self._settings).ensure_site_beacon(
                metrics_slug, site.name
            )
            if provisioned_key:
                beacon_key = provisioned_key
                site.metrics_beacon_key_enc = encrypt_secret(provisioned_key)
                if not site.metrics_site_slug:
                    site.metrics_site_slug = metrics_slug
        beacon_url = f"{self._settings.metrics_base_url.rstrip('/')}/v1/beacon.js"
        snapshot = map_document_to_ssg_snapshot(
            document,
            site,
            beacon_url=beacon_url,
            beacon_key=beacon_key,
            canonical_url=site.live_url,
        )

        deployment = await self._repo.create_deployment(
            site_id=site.id,
            document_id=document.id,
            triggered_by=actor.id,
            provider=provider_key,
            artifact_sha256=document.last_artifact_sha256,
            status="building",
        )
        site.status = "building"

        site_template = await self._repo.get_site_template(site.id)
        theme_css = serialize_theme_css(site_template, document)

        try:
            result = await adapter.deploy(
                DeployContext(
                    deployment_id=deployment.id,
                    site=site,
                    document=document,
                    snapshot=snapshot,
                    integration=integration,
                    deploy_target=deploy_target,
                    theme_css=theme_css,
                )
            )
        except HTTPException as exc:
            deployment.status = "error"
            deployment.log_summary = str(exc.detail)
            deployment.finished_at = datetime.now(timezone.utc)
            site.status = "error"
            await self._repo.record_audit(
                actor.id,
                "SITE_PUBLISH_ERROR",
                "deployment",
                str(deployment.id),
                {"site_id": str(site.id), "error": str(exc.detail)},
            )
            await self._repo.commit()
            raise

        deployment.status = result.status
        deployment.commit_sha = result.commit_sha
        deployment.deploy_url = result.deploy_url
        deployment.log_summary = result.log_summary
        deployment.github_run_id = result.github_run_id
        if result.status in ("live", "error"):
            deployment.finished_at = datetime.now(timezone.utc)
            site.status = result.status
            if result.status == "live":
                if result.deploy_url:
                    site.live_url = result.deploy_url
                document.status = "published"
                document.published_at = datetime.now(timezone.utc)

        await self._repo.record_audit(
            actor.id,
            "SITE_PUBLISH",
            "deployment",
            str(deployment.id),
            {
                "site_id": str(site.id),
                "document_id": str(document.id),
                "provider": provider_key,
                "status": deployment.status,
                "commit_sha": deployment.commit_sha,
            },
        )
        await self._repo.commit()
        return deployment

    async def publish_site(
        self, site_id: UUID, actor: User, payload: PublishRequest | None = None
    ) -> Deployment:
        request_data = payload or PublishRequest()
        site = await self._repo.get_site(site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")

        if request_data.document_id is not None:
            document = await self._repo.get_document(request_data.document_id)
            if document is None:
                raise HTTPException(status_code=404, detail="Document not found")
        else:
            document = await self._repo.get_latest_site_document(site_id)
            if document is None:
                raise HTTPException(
                    status_code=400, detail="Site has no documents to publish"
                )

        return await self._publish_site_and_document(
            site, document, actor, request_data
        )

    async def publish_document(
        self,
        document_id: UUID,
        actor: User,
        payload: PublishRequest | None = None,
    ) -> Deployment:
        document = await self._repo.get_document(document_id)
        if document is None:
            raise HTTPException(status_code=404, detail="Document not found")
        site = await self._repo.get_site(document.site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")
        request_data = payload or PublishRequest(document_id=document.id)
        return await self._publish_site_and_document(
            site, document, actor, request_data
        )

    async def list_deployments(self, site_id: UUID) -> list[Deployment]:
        site = await self._repo.get_site(site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site not found")
        return await self._repo.list_deployments(site_id)

    async def handle_github_webhook(
        self, raw_body: bytes, signature_header: str | None
    ) -> Deployment:
        secret = self._settings.github_webhook_secret
        if not secret or not signature_header:
            raise HTTPException(
                status_code=401, detail="Missing or unconfigured webhook signature"
            )

        expected = f"sha256={hmac_sha256(raw_body, secret)}"
        if not hmac.compare_digest(expected, signature_header.strip()):
            raise HTTPException(status_code=401, detail="Invalid webhook signature")

        try:
            parsed = json.loads(raw_body.decode("utf-8"))
            payload = GitHubWebhookPayload.model_validate(parsed)
        except (UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
            raise HTTPException(status_code=422, detail="Invalid webhook payload") from exc

        deployment = await self._repo.get_deployment(payload.deployment_id)
        if deployment is None:
            raise HTTPException(status_code=404, detail="Deployment not found")

        deployment.status = payload.status
        if payload.commit_sha:
            deployment.commit_sha = payload.commit_sha
        if payload.live_url:
            deployment.deploy_url = payload.live_url
        if payload.logs_url:
            deployment.log_summary = payload.logs_url
        if payload.github_run_id:
            deployment.github_run_id = payload.github_run_id
        deployment.finished_at = datetime.now(timezone.utc)

        site = await self._repo.get_site(deployment.site_id)
        if site is not None:
            site.status = payload.status
            if payload.status == "live" and payload.live_url:
                site.live_url = payload.live_url

        if payload.status == "live" and deployment.document_id is not None:
            document = await self._repo.get_document(deployment.document_id)
            if document is not None:
                document.status = "published"
                document.published_at = datetime.now(timezone.utc)

        await self._repo.record_audit(
            None,
            "WEBHOOK_GITHUB_DEPLOY",
            "deployment",
            str(deployment.id),
            {
                "status": payload.status,
                "commit_sha": payload.commit_sha,
                "live_url": payload.live_url,
                "logs_url": payload.logs_url,
            },
        )
        await self._repo.commit()
        return deployment
