import asyncio
import json
import os
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import AuditLog, Document
from app.db.session import AsyncSessionLocal
from app.main import app
from app.modules.documents.router import get_ssg_client
from app.modules.publishing.ssg_client import HttpxSsgClient


def _create_site_and_doc(client, headers):
    site_slug = f"preview-site-{uuid4().hex[:8]}"
    site_res = client.post(
        "/api/v1/sites",
        headers=headers,
        json={
            "name": "Preview Site",
            "slug": site_slug,
            "site_type": "blog",
            "engine_preference": "astro",
            "metrics_site_slug": f"{site_slug}-metrics",
        },
    )
    assert site_res.status_code == 201, site_res.text
    site = site_res.json()

    doc_res = client.post(
        f"/api/v1/sites/{site['id']}/documents",
        headers=headers,
        json={
            "slug": f"post-{uuid4().hex[:8]}",
            "title": "Post de Previsualización",
            "seo_title": "SEO Preview Title",
            "seo_desc": "SEO Preview Description",
            "blocks_json": [
                {"type": "h2", "text": "Subtítulo"},
                {"type": "paragraph", "text": "Contenido de prueba"},
            ],
        },
    )
    assert doc_res.status_code == 201, doc_res.text
    return site, doc_res.json()


def test_preview_post_sends_internal_key_persists_ssg_metadata_and_returns_html(
    client, admin_headers, viewer_headers
):
    _site, doc = _create_site_and_doc(client, admin_headers)
    doc_id = doc["id"]
    recorded_requests: list[tuple[str, str, dict, dict | None]] = []
    expected_page_id = f"page-{uuid4().hex[:10]}"
    expected_sha = "a" * 64
    compiled_html = "<!DOCTYPE html><html><head><title>SEO Preview Title</title></head><body><h1>OK</h1></body></html>"

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else None
        recorded_requests.append(
            (request.method, request.url.path, dict(request.headers), body)
        )
        if request.method == "POST" and request.url.path == "/api/v1/pages":
            return httpx.Response(
                201,
                json={
                    "page_id": expected_page_id,
                    "document_id": doc_id,
                    "slug": body["slug"],
                    "content_type": body["content_type"],
                    "status": "COMPLETED",
                    "checksum_sha256": expected_sha,
                    "engine": "astro",
                    "created_at": "2026-11-28T00:00:00Z",
                },
            )
        if (
            request.method == "GET"
            and request.url.path == f"/api/v1/pages/{expected_page_id}/content"
        ):
            return httpx.Response(200, text=compiled_html)
        return httpx.Response(404)

    mock_client = HttpxSsgClient(
        get_settings(), transport=httpx.MockTransport(handler)
    )
    app.dependency_overrides[get_ssg_client] = lambda: mock_client
    try:
        forbidden = client.post(
            f"/api/v1/documents/{doc_id}/preview", headers=viewer_headers
        )
        assert forbidden.status_code == 403

        unauth = client.post(f"/api/v1/documents/{doc_id}/preview")
        assert unauth.status_code == 401

        res = client.post(
            f"/api/v1/documents/{doc_id}/preview", headers=admin_headers
        )
        assert res.status_code == 200, res.text
        assert "text/html" in res.headers["content-type"]
        assert res.headers["x-ssg-page-id"] == expected_page_id
        assert res.headers["x-artifact-sha256"] == expected_sha
        assert compiled_html == res.text
    finally:
        app.dependency_overrides.pop(get_ssg_client, None)

    assert len(recorded_requests) == 2
    post_method, post_path, post_headers, post_body = recorded_requests[0]
    assert (post_method, post_path) == ("POST", "/api/v1/pages")
    assert post_headers.get("x-internal-key") == os.environ["INTERNAL_SERVICE_KEY"]
    assert post_body["metadata_values"]["seo_title"] == "SEO Preview Title"
    assert post_body["metadata_values"]["analytics"]["beacon_url"].endswith(
        "/v1/beacon.js"
    )

    async def _read_doc():
        async with AsyncSessionLocal() as db:
            return await db.get(Document, UUID(doc_id))

    stored_doc = asyncio.run(_read_doc())
    assert stored_doc is not None
    assert stored_doc.ssg_page_id == expected_page_id
    assert stored_doc.last_artifact_sha256 == expected_sha


def test_preview_get_auto_regenerates_on_ssg_404_ephemeral_disk_loss(
    client, admin_headers
):
    _site, doc = _create_site_and_doc(client, admin_headers)
    doc_id = doc["id"]
    initial_page_id = f"page-old-{uuid4().hex[:8]}"
    rebuilt_page_id = f"page-new-{uuid4().hex[:8]}"
    rebuilt_sha = "b" * 64
    rebuilt_html = "<!DOCTYPE html><html><body>Recovered Artifact</body></html>"

    async def _seed_existing_page_id():
        async with AsyncSessionLocal() as db:
            row = await db.get(Document, UUID(doc_id))
            row.ssg_page_id = initial_page_id
            row.last_artifact_sha256 = "0" * 64
            await db.commit()

    asyncio.run(_seed_existing_page_id())

    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        assert (
            request.headers.get("x-internal-key") == os.environ["INTERNAL_SERVICE_KEY"]
        )
        if (
            request.method == "GET"
            and request.url.path == f"/api/v1/pages/{initial_page_id}/content"
        ):
            # Simulate Render ephemeral disk reset -> 404
            return httpx.Response(404, json={"detail": "Not found"})
        if request.method == "POST" and request.url.path == "/api/v1/pages":
            body = json.loads(request.content.decode("utf-8"))
            return httpx.Response(
                201,
                json={
                    "page_id": rebuilt_page_id,
                    "document_id": doc_id,
                    "slug": body["slug"],
                    "content_type": body["content_type"],
                    "status": "COMPLETED",
                    "checksum_sha256": rebuilt_sha,
                    "engine": "astro",
                    "created_at": "2026-11-28T00:00:00Z",
                },
            )
        if (
            request.method == "GET"
            and request.url.path == f"/api/v1/pages/{rebuilt_page_id}/content"
        ):
            return httpx.Response(200, text=rebuilt_html)
        return httpx.Response(500)

    mock_client = HttpxSsgClient(
        get_settings(), transport=httpx.MockTransport(handler)
    )
    app.dependency_overrides[get_ssg_client] = lambda: mock_client
    try:
        res = client.get(
            f"/api/v1/documents/{doc_id}/preview", headers=admin_headers
        )
        assert res.status_code == 200, res.text
        assert res.text == rebuilt_html
        assert res.headers["x-auto-regenerated"] == "true"
        assert res.headers["x-ssg-page-id"] == rebuilt_page_id
        assert res.headers["x-artifact-sha256"] == rebuilt_sha
    finally:
        app.dependency_overrides.pop(get_ssg_client, None)

    assert calls == [
        ("GET", f"/api/v1/pages/{initial_page_id}/content"),
        ("POST", "/api/v1/pages"),
        ("GET", f"/api/v1/pages/{rebuilt_page_id}/content"),
    ]

    async def _verify_db_and_audit():
        async with AsyncSessionLocal() as db:
            row = await db.get(Document, UUID(doc_id))
            audit = await db.execute(
                select(AuditLog).where(
                    AuditLog.action == "DOCUMENT_PREVIEW_AUTO_REGEN",
                    AuditLog.resource_id == doc_id,
                )
            )
            return row, list(audit.scalars().all())

    updated_doc, audit_events = asyncio.run(_verify_db_and_audit())
    assert updated_doc.ssg_page_id == rebuilt_page_id
    assert updated_doc.last_artifact_sha256 == rebuilt_sha
    assert len(audit_events) == 1
