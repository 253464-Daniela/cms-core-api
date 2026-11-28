from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

DocumentStatus = Literal["draft", "review", "published", "archived"]
JsonValue = dict[str, Any] | list[Any] | None
BlocksValue = list[dict[str, Any]] | dict[str, Any]


class DocumentCreate(BaseModel):
    slug: str
    title: str
    blocks_json: BlocksValue
    excerpt: str | None = None
    cover_image: str | None = None
    status: DocumentStatus = "draft"
    category: str | None = None
    tags: JsonValue = None
    author_name: str | None = None
    seo_title: str | None = None
    seo_desc: str | None = None
    show_toc: bool = False
    typography: JsonValue = None
    change_summary: str | None = None


class DocumentUpdate(BaseModel):
    slug: str | None = None
    title: str | None = None
    blocks_json: BlocksValue | None = None
    excerpt: str | None = None
    cover_image: str | None = None
    status: DocumentStatus | None = None
    category: str | None = None
    tags: JsonValue = None
    author_name: str | None = None
    seo_title: str | None = None
    seo_desc: str | None = None
    show_toc: bool | None = None
    typography: JsonValue = None
    change_summary: str | None = None


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    site_id: UUID
    slug: str
    title: str | None
    excerpt: str | None
    cover_image: str | None
    status: str
    category: str | None
    tags: JsonValue
    author_name: str | None
    seo_title: str | None
    seo_desc: str | None
    show_toc: bool
    typography: JsonValue
    blocks_json: JsonValue
    ssg_page_id: str | None
    last_artifact_sha256: str | None
    published_at: datetime | None
    updated_at: datetime


class DocumentRevisionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    document_id: UUID
    version: int
    slug: str
    title: str | None
    excerpt: str | None
    status: str
    seo_title: str | None
    seo_desc: str | None
    blocks_json: JsonValue
    author_id: UUID | None
    change_summary: str | None
    created_at: datetime


class SSGSnapshotResponse(BaseModel):
    document_id: str
    slug: str
    content_type: str
    frozen_template: dict[str, Any]
    canvas_blocks: list[dict[str, Any]]
    metadata_values: dict[str, Any]
    engine_hint: str | None
