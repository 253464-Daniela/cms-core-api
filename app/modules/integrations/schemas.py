from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

IntegrationProvider = Literal["github", "webhook", "google", "cloudflare", "netlify"]
JsonValue = dict[str, Any] | list[Any] | None


class IntegrationCreate(BaseModel):
    provider: IntegrationProvider
    access_token: str | None = None
    refresh_token: str | None = None
    webhook_secret: str | None = None
    token_expires_at: datetime | None = None
    scopes: list[str] | None = None
    metadata: dict[str, Any] | None = None


class IntegrationUpdate(BaseModel):
    access_token: str | None = None
    refresh_token: str | None = None
    webhook_secret: str | None = None
    token_expires_at: datetime | None = None
    scopes: list[str] | None = None
    metadata: dict[str, Any] | None = None


class GoogleAuthorizeResponse(BaseModel):
    authorization_url: str
    state: str


class GoogleCallbackRequest(BaseModel):
    code: str
    state: str | None = None


class GoogleSiteBindingRequest(BaseModel):
    ga4_measurement_id: str | None = None
    ga4_property_id: str | None = None
    gsc_site_url: str | None = None


class IntegrationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    provider: str
    has_access_token: bool = False
    has_refresh_token: bool = False
    token_expires_at: datetime | None = None
    scopes: JsonValue = None
    metadata: dict[str, Any] | None = None
    updated_at: datetime

    @classmethod
    def from_orm_safe(cls, model: Any) -> "IntegrationResponse":
        meta = (
            dict(model.integration_metadata)
            if isinstance(model.integration_metadata, dict)
            else None
        )
        return cls(
            id=model.id,
            user_id=model.user_id,
            provider=model.provider,
            has_access_token=bool(model.encrypted_access_token),
            has_refresh_token=bool(model.encrypted_refresh_token),
            token_expires_at=model.token_expires_at,
            scopes=model.scopes,
            metadata=meta,
            updated_at=model.updated_at,
        )
