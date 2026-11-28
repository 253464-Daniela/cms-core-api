from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

SiteType = Literal["landing", "blog"]
Engine = Literal["astro", "hugo", "quarto"]
DeployProvider = Literal[
    "github_pages", "webhook", "external_webhook", "cloudflare", "netlify"
]
SiteStatus = Literal["draft", "building", "live", "error"]
JsonValue = dict[str, Any] | list[Any] | None


class SiteCreate(BaseModel):
    name: str
    slug: str
    site_type: SiteType
    engine_preference: Engine = "astro"
    template_repo: str | None = None
    github_repo_full_name: str | None = None
    github_branch: str = "main"
    live_url: str | None = None
    deploy_provider: DeployProvider = "github_pages"
    deploy_target_id: UUID | None = None
    status: SiteStatus = "draft"
    metrics_site_slug: str | None = None
    metrics_beacon_key_enc: str | None = None
    ga4_measurement_id: str | None = None
    ga4_property_id: str | None = None
    gsc_site_url: str | None = None
    theme_config: JsonValue = None


class SiteUpdate(BaseModel):
    name: str | None = None
    slug: str | None = None
    site_type: SiteType | None = None
    engine_preference: Engine | None = None
    template_repo: str | None = None
    github_repo_full_name: str | None = None
    github_branch: str | None = None
    live_url: str | None = None
    deploy_provider: DeployProvider | None = None
    deploy_target_id: UUID | None = None
    status: SiteStatus | None = None
    metrics_site_slug: str | None = None
    metrics_beacon_key_enc: str | None = None
    ga4_measurement_id: str | None = None
    ga4_property_id: str | None = None
    gsc_site_url: str | None = None
    theme_config: JsonValue = None


class SiteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    name: str
    slug: str
    site_type: str
    engine_preference: str
    template_repo: str | None
    github_repo_full_name: str | None
    github_branch: str
    live_url: str | None
    deploy_provider: str
    deploy_target_id: UUID | None
    status: str
    metrics_site_slug: str | None
    ga4_measurement_id: str | None
    ga4_property_id: str | None
    gsc_site_url: str | None
    theme_config: JsonValue
    created_at: datetime
    updated_at: datetime


class PublicSiteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    site_type: str
    status: str
