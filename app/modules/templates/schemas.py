from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

JsonValue = dict[str, Any] | list[Any] | None


class TemplateCreate(BaseModel):
    name: str
    target_site_id: UUID | None = None
    scenarios: JsonValue = None
    blog_layer: JsonValue = None
    article_type_layers: JsonValue = None
    block_layers: JsonValue = None


class TemplateUpdate(BaseModel):
    name: str | None = None
    target_site_id: UUID | None = None
    scenarios: JsonValue = None
    blog_layer: JsonValue = None
    article_type_layers: JsonValue = None
    block_layers: JsonValue = None


class TemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    owner_id: UUID
    name: str
    target_site_id: UUID | None
    scenarios: JsonValue
    blog_layer: JsonValue
    article_type_layers: JsonValue
    block_layers: JsonValue
    created_at: datetime
    updated_at: datetime
