from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from app.db.models import DeployTarget, Deployment, Document, Integration, Site, Template


@dataclass
class DeployContext:
    deployment_id: UUID
    site: Site
    document: Document
    snapshot: dict[str, Any]
    integration: Integration | None = None
    deploy_target: DeployTarget | None = None
    theme_css: str | None = None


@dataclass
class DeployResult:
    provider: str
    status: str
    commit_sha: str | None = None
    deploy_url: str | None = None
    log_summary: str | None = None
    github_run_id: str | None = None


class SsgClientPort(Protocol):
    """Outbound port for communicating with static-sites-generator (:8001)."""

    async def create_page(self, snapshot: dict[str, Any]) -> dict[str, Any]: ...

    async def get_page_content(self, page_id: str) -> bytes | None: ...

    async def verify_page(self, page_id: str) -> dict[str, Any] | None: ...


class DeployAdapter(Protocol):
    """Outbound port for static site deployment providers."""

    async def deploy(self, context: DeployContext) -> DeployResult: ...


class PublishingRepositoryPort(Protocol):
    async def get_site(self, site_id: UUID) -> Site | None: ...

    async def get_document(self, document_id: UUID) -> Document | None: ...

    async def get_latest_site_document(self, site_id: UUID) -> Document | None: ...

    async def get_latest_integration(self, provider: str) -> Integration | None: ...

    async def get_deploy_target(self, target_id: UUID) -> DeployTarget | None: ...

    async def get_site_template(self, site_id: UUID) -> Template | None: ...

    async def get_deployment(self, deployment_id: UUID) -> Deployment | None: ...

    async def list_deployments(self, site_id: UUID) -> list[Deployment]: ...

    async def create_deployment(
        self,
        *,
        site_id: UUID,
        document_id: UUID | None,
        triggered_by: UUID,
        provider: str,
        artifact_sha256: str | None,
        status: str,
    ) -> Deployment: ...

    async def get_next_revision_version(self, document_id: UUID) -> int: ...

    async def create_revision(
        self,
        *,
        document: Document,
        version: int,
        author_id: UUID | None,
        change_summary: str | None,
    ) -> None: ...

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
