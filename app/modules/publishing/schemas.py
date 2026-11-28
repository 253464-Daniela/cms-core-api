from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class PublishRequest(BaseModel):
    document_id: UUID | None = None
    change_summary: str | None = None
    integration_id: UUID | None = None


class DeploymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    site_id: UUID
    document_id: UUID | None
    triggered_by: UUID
    provider: str
    ssg_build_id: str | None
    github_run_id: str | None
    commit_sha: str | None
    artifact_sha256: str | None
    status: str
    deploy_url: str | None
    log_summary: str | None
    created_at: datetime
    finished_at: datetime | None


class GitHubWebhookPayload(BaseModel):
    deployment_id: UUID
    commit_sha: str | None = None
    status: Literal["live", "error"]
    live_url: str | None = None
    logs_url: str | None = None
    github_run_id: str | None = None


class WebhookAckResponse(BaseModel):
    status: str
    deployment_id: UUID
    deployment_status: str
