import asyncio
import base64
import json
import os
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.crypto import decrypt_secret, hmac_sha256
from app.db.models import AuditLog, Deployment, Document, Integration, Site
from app.db.session import AsyncSessionLocal
from app.main import app
from app.modules.publishing.github_adapter import GitHubPagesAdapter
from app.modules.publishing.router import get_deploy_adapters
from app.modules.publishing.webhook_adapter import WebhookExternalAdapter


def test_integrations_crud_encrypts_secrets_and_enforces_admin_rbac(
    client, admin_headers, viewer_headers
):
    secret_token = "ghp_super_secret_token_12345"
    assert client.get("/api/v1/integrations", headers=viewer_headers).status_code == 403
    assert client.get("/api/v1/integrations").status_code == 401

    created = client.post(
        "/api/v1/integrations",
        headers=admin_headers,
        json={
            "provider": "github",
            "access_token": secret_token,
            "scopes": ["repo", "pages"],
            "metadata": {"owner": "acme-org"},
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["provider"] == "github"
    assert body["has_access_token"] is True
    assert body["has_refresh_token"] is False
    assert secret_token not in json.dumps(body)
    assert "encrypted_access_token" not in body

    integration_id = body["id"]

    async def _read_integration():
        async with AsyncSessionLocal() as db:
            return await db.get(Integration, UUID(integration_id))

    stored = asyncio.run(_read_integration())
    assert stored is not None
    assert stored.encrypted_access_token.startswith("v1:")
    assert decrypt_secret(stored.encrypted_access_token) == secret_token

    updated = client.patch(
        f"/api/v1/integrations/{integration_id}",
        headers=admin_headers,
        json={"metadata": {"owner": "acme-updated"}},
    )
    assert updated.status_code == 200
    assert updated.json()["metadata"] == {"owner": "acme-updated"}

    deleted = client.delete(
        f"/api/v1/integrations/{integration_id}", headers=admin_headers
    )
    assert deleted.status_code == 204


def test_publish_landing_and_blog_via_github_adapter_and_webhook_hmac_lifecycle(
    client, admin_headers, viewer_headers
):
    gh_token = "ghp_live_integration_token"
    integ_res = client.post(
        "/api/v1/integrations",
        headers=admin_headers,
        json={"provider": "github", "access_token": gh_token},
    )
    assert integ_res.status_code == 201
    integ_id = integ_res.json()["id"]

    try:
        # 1) Blog site with multiline + quotes in seoTitle/seoDesc
        blog_slug = f"blog-pub-{uuid4().hex[:8]}"
        blog_site = client.post(
            "/api/v1/sites",
            headers=admin_headers,
            json={
                "name": "Tech Blog",
                "slug": blog_slug,
                "site_type": "blog",
                "engine_preference": "astro",
                "github_repo_full_name": f"acme/{blog_slug}",
                "deploy_provider": "github_pages",
            },
        ).json()

        doc_slug = "guia-astro"
        blog_doc = client.post(
            f"/api/v1/sites/{blog_site['id']}/documents",
            headers=admin_headers,
            json={
                "slug": doc_slug,
                "title": 'Título "Especial"\nSegunda línea',
                "seo_title": 'SEO "Blog"',
                "seo_desc": "Desc línea 1\nDesc línea 2",
                "author_name": "Ada Lovelace",
                "category": "Ingeniería",
                "tags": ["astro", "ci"],
                "blocks_json": [
                    {"type": "h2", "text": "Introducción"},
                    {"type": "paragraph", "text": "Contenido del blog"},
                    {"type": "code", "language": "bash", "code": "npm run build"},
                ],
            },
        ).json()

        # 2) Landing site
        landing_slug = f"landing-pub-{uuid4().hex[:8]}"
        landing_site = client.post(
            "/api/v1/sites",
            headers=admin_headers,
            json={
                "name": "Landing Product",
                "slug": landing_slug,
                "site_type": "landing",
                "engine_preference": "astro",
                "github_repo_full_name": f"acme/{landing_slug}",
                "deploy_provider": "github_pages",
            },
        ).json()

        landing_doc = client.post(
            f"/api/v1/sites/{landing_site['id']}/documents",
            headers=admin_headers,
            json={
                "slug": "home",
                "title": "Producto Estelar",
                "seo_title": "Producto Estelar SEO",
                "seo_desc": "Landing SEO description",
                "blocks_json": [
                    {"type": "paragraph", "text": "Hero copy"},
                    {"type": "divider"},
                ],
            },
        ).json()

        committed_files: dict[str, str] = {}
        gh_requests: list[tuple[str, str, str | None]] = []

        def gh_handler(request: httpx.Request) -> httpx.Response:
            gh_requests.append(
                (request.method, request.url.path, request.headers.get("authorization"))
            )
            if request.method == "GET" and request.url.path.startswith("/repos/acme/"):
                if request.url.path.endswith("/pages"):
                    return httpx.Response(200, json={"status": "built"})
                if "/contents/" in request.url.path:
                    return httpx.Response(404, json={"message": "Not Found"})
                return httpx.Response(200, json={"full_name": "acme/repo"})
            if request.method == "PUT" and "/contents/" in request.url.path:
                payload = json.loads(request.content.decode("utf-8"))
                decoded = base64.b64decode(payload["content"]).decode("utf-8")
                committed_files[request.url.path] = decoded
                return httpx.Response(
                    201,
                    json={"commit": {"sha": "abc123def4567890"}},
                )
            return httpx.Response(404)

        settings = get_settings()
        app.dependency_overrides[get_deploy_adapters] = lambda: {
            "github_pages": GitHubPagesAdapter(
                settings, transport=httpx.MockTransport(gh_handler)
            ),
            "webhook": WebhookExternalAdapter(settings),
        }

        try:
            # Viewer cannot publish
            assert (
                client.post(
                    f"/api/v1/sites/{blog_site['id']}/publish",
                    headers=viewer_headers,
                ).status_code
                == 403
            )

            pub_blog = client.post(
                f"/api/v1/sites/{blog_site['id']}/publish",
                headers=admin_headers,
                json={"document_id": blog_doc["id"]},
            )
            assert pub_blog.status_code == 200, pub_blog.text
            blog_dep = pub_blog.json()
            assert blog_dep["status"] == "building"
            assert blog_dep["commit_sha"] == "abc123def4567890"
            assert blog_dep["provider"] == "github_pages"

            md_path = f"/repos/acme/{blog_slug}/contents/src/content/posts/{doc_slug}.md"
            assert md_path in committed_files
            md_text = committed_files[md_path]
            assert 'title: "Título \\"Especial\\"\\nSegunda línea"' in md_text
            assert 'seoTitle: "SEO \\"Blog\\""' in md_text
            assert 'seoDesc: "Desc línea 1\\nDesc línea 2"' in md_text
            assert "## Introducción" in md_text

            pub_landing = client.post(
                f"/api/v1/documents/{landing_doc['id']}/publish",
                headers=admin_headers,
            )
            assert pub_landing.status_code == 200, pub_landing.text
            json_path = f"/repos/acme/{landing_slug}/contents/src/data/content.json"
            assert json_path in committed_files
            landing_json = json.loads(committed_files[json_path])
            assert landing_json["seoTitle"] == "Producto Estelar SEO"
            assert len(landing_json["blocks"]) == 2
        finally:
            app.dependency_overrides.pop(get_deploy_adapters, None)

        assert all(auth == f"Bearer {gh_token}" for _, _, auth in gh_requests)

        deployments = client.get(
            f"/api/v1/sites/{blog_site['id']}/deployments", headers=admin_headers
        )
        assert deployments.status_code == 200
        assert len(deployments.json()) == 1

        # Webhook HMAC verification
        webhook_payload = json.dumps(
            {
                "deployment_id": blog_dep["id"],
                "commit_sha": "finalsha999",
                "status": "live",
                "live_url": f"https://acme.github.io/{blog_slug}/",
                "logs_url": "https://github.com/acme/repo/actions/runs/42",
            }
        ).encode("utf-8")

        missing_sig = client.post(
            "/api/v1/webhooks/github",
            content=webhook_payload,
            headers={"Content-Type": "application/json"},
        )
        assert missing_sig.status_code == 401

        invalid_sig = client.post(
            "/api/v1/webhooks/github",
            content=webhook_payload,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": "sha256=" + ("0" * 64),
            },
        )
        assert invalid_sig.status_code == 401

        valid_sig = (
            "sha256="
            + hmac_sha256(webhook_payload, os.environ["GITHUB_WEBHOOK_SECRET"])
        )
        ok_webhook = client.post(
            "/api/v1/webhooks/github",
            content=webhook_payload,
            headers={
                "Content-Type": "application/json",
                "X-Hub-Signature-256": valid_sig,
            },
        )
        assert ok_webhook.status_code == 200, ok_webhook.text
        assert ok_webhook.json()["deployment_status"] == "live"

        async def _verify_final_state():
            async with AsyncSessionLocal() as db:
                dep = await db.get(Deployment, UUID(blog_dep["id"]))
                site = await db.get(Site, UUID(blog_site["id"]))
                doc = await db.get(Document, UUID(blog_doc["id"]))
                audits = await db.execute(
                    select(AuditLog).where(
                        AuditLog.action == "WEBHOOK_GITHUB_DEPLOY",
                        AuditLog.resource_id == blog_dep["id"],
                    )
                )
                return dep, site, doc, list(audits.scalars().all())

        dep_row, site_row, doc_row, audit_rows = asyncio.run(_verify_final_state())
        assert dep_row.status == "live"
        assert dep_row.commit_sha == "finalsha999"
        assert dep_row.deploy_url == f"https://acme.github.io/{blog_slug}/"
        assert site_row.status == "live"
        assert site_row.live_url == f"https://acme.github.io/{blog_slug}/"
        assert doc_row.status == "published"
        assert len(audit_rows) == 1
    finally:
        client.delete(f"/api/v1/integrations/{integ_id}", headers=admin_headers)


def test_publish_via_external_webhook_adapter_signs_hmac_payload(
    client, admin_headers
):
    ext_secret = "external-target-secret-xyz"
    ext_url = "https://external-host.test/hooks/deploy"
    integ_res = client.post(
        "/api/v1/integrations",
        headers=admin_headers,
        json={
            "provider": "webhook",
            "webhook_secret": ext_secret,
            "metadata": {"endpoint_url": ext_url, "name": "Cloudflare Hook"},
        },
    )
    assert integ_res.status_code == 201
    integ_id = integ_res.json()["id"]

    try:
        site = client.post(
            "/api/v1/sites",
            headers=admin_headers,
            json={
                "name": "External Landing",
                "slug": f"ext-{uuid4().hex[:8]}",
                "site_type": "landing",
                "engine_preference": "astro",
                "deploy_provider": "webhook",
            },
        ).json()
        doc = client.post(
            f"/api/v1/sites/{site['id']}/documents",
            headers=admin_headers,
            json={
                "slug": "home",
                "title": "External Home",
                "blocks_json": [{"type": "paragraph", "text": "Hola externo"}],
            },
        ).json()

        captured: list[tuple[bytes, str]] = []

        def ext_handler(request: httpx.Request) -> httpx.Response:
            captured.append(
                (request.content, request.headers.get("x-hub-signature-256", ""))
            )
            return httpx.Response(200, json={"status": "live", "live_url": ext_url})

        settings = get_settings()
        app.dependency_overrides[get_deploy_adapters] = lambda: {
            "github_pages": GitHubPagesAdapter(settings),
            "webhook": WebhookExternalAdapter(
                settings, transport=httpx.MockTransport(ext_handler)
            ),
        }
        try:
            pub = client.post(
                f"/api/v1/sites/{site['id']}/publish",
                headers=admin_headers,
                json={"document_id": doc["id"]},
            )
            assert pub.status_code == 200, pub.text
            assert pub.json()["status"] == "live"
            assert pub.json()["provider"] == "webhook"
        finally:
            app.dependency_overrides.pop(get_deploy_adapters, None)

        assert len(captured) == 1
        raw_body, sig = captured[0]
        assert sig == f"sha256={hmac_sha256(raw_body, ext_secret)}"
    finally:
        client.delete(f"/api/v1/integrations/{integ_id}", headers=admin_headers)
