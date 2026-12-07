import asyncio
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select

from app.db.models import AuditLog, Base
from app.db.session import AsyncSessionLocal


def _create_site(client, headers, **overrides):
    slug = f"sitio-{uuid4().hex[:12]}"
    payload = {
        "name": f"Sitio {slug}",
        "slug": slug,
        "site_type": "blog",
        "engine_preference": "astro",
    }
    payload.update(overrides)
    response = client.post("/api/v1/sites", headers=headers, json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_should_return_health_admin_login_and_me_without_password_hash(client):
    health = client.get("/health")

    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.local", "password": "AdminPass123!"},
    )

    assert login.status_code == 200
    access_token = login.json()["access_token"]

    me = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
    )

    assert me.status_code == 200
    body = me.json()
    assert body["email"] == "admin@test.local"
    assert body["role"] == "admin"
    assert "password_hash" not in body


def test_should_register_viewer_user_and_reject_unauthenticated_or_duplicate(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    assert (
        client.get(
            "/api/v1/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}
        ).status_code
        == 401
    )

    email = f"registered-{uuid4().hex[:10]}@test.local"
    password = "RegisterPass123!"
    registered = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Registered Viewer", "password": password},
    )

    assert registered.status_code == 201, registered.text
    user_body = registered.json()
    assert user_body["email"] == email
    assert user_body["role"] == "viewer"
    assert "password_hash" not in user_body

    duplicate = client.post(
        "/api/v1/auth/register",
        json={"email": email, "full_name": "Duplicate", "password": password},
    )
    assert duplicate.status_code == 409

    login = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert client.get("/api/v1/users", headers=headers).status_code == 403


def test_should_allow_admin_to_manage_user_roles_and_forbid_viewer(
    client, admin_headers, viewer_headers
):
    email = f"editor-{uuid4().hex[:10]}@test.local"
    created = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": email,
            "full_name": "Promoted User",
            "password": "UserPass123!",
            "role": "viewer",
        },
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]

    forbidden = client.patch(
        f"/api/v1/users/{user_id}/role",
        headers=viewer_headers,
        json={"role": "admin"},
    )
    assert forbidden.status_code == 403

    promoted = client.patch(
        f"/api/v1/users/{user_id}/role",
        headers=admin_headers,
        json={"role": "editor"},
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "editor"


def test_should_forbid_viewer_from_creating_sites_and_documents(
    client, admin_headers, viewer_headers
):
    site_payload = {
        "name": "Sitio prohibido",
        "slug": f"sitio-{uuid4().hex[:12]}",
        "site_type": "blog",
        "engine_preference": "astro",
    }
    site_response = client.post(
        "/api/v1/sites", headers=viewer_headers, json=site_payload
    )

    assert site_response.status_code == 403

    site = _create_site(client, admin_headers)
    document_payload = {
        "slug": f"documento-{uuid4().hex[:12]}",
        "title": "Documento prohibido",
        "blocks_json": [{"type": "paragraph", "text": "Contenido"}],
    }
    document_response = client.post(
        f"/api/v1/sites/{site['id']}/documents",
        headers=viewer_headers,
        json=document_payload,
    )

    assert document_response.status_code == 403


def test_should_support_full_crud_for_sites_and_templates(client, admin_headers):
    site = _create_site(client, admin_headers)
    site_id = site["id"]

    listed_sites = client.get("/api/v1/sites", headers=admin_headers)
    assert listed_sites.status_code == 200
    assert any(item["id"] == site_id for item in listed_sites.json())

    updated_site = client.patch(
        f"/api/v1/sites/{site_id}",
        headers=admin_headers,
        json={"name": "Sitio actualizado", "status": "live"},
    )
    assert updated_site.status_code == 200
    assert updated_site.json()["name"] == "Sitio actualizado"
    assert updated_site.json()["status"] == "live"

    template_created = client.post(
        "/api/v1/templates",
        headers=admin_headers,
        json={
            "name": "Plantilla Base",
            "target_site_id": site_id,
            "blog_layer": {"layout": "editorial"},
            "article_type_layers": {"post": True},
            "block_layers": {"callout": "bordered"},
        },
    )
    assert template_created.status_code == 201
    template_id = template_created.json()["id"]

    template_updated = client.patch(
        f"/api/v1/templates/{template_id}",
        headers=admin_headers,
        json={"name": "Plantilla Editada"},
    )
    assert template_updated.status_code == 200
    assert template_updated.json()["name"] == "Plantilla Editada"

    assert (
        client.delete(f"/api/v1/templates/{template_id}", headers=admin_headers).status_code
        == 204
    )
    assert (
        client.get(f"/api/v1/templates/{template_id}", headers=admin_headers).status_code
        == 404
    )

    assert (
        client.delete(f"/api/v1/sites/{site_id}", headers=admin_headers).status_code == 204
    )
    assert client.get(f"/api/v1/sites/{site_id}", headers=admin_headers).status_code == 404


def test_should_create_site_document_revisions_and_snapshot_with_valid_uuids(
    client, admin_headers
):
    site_slug = f"blog-{uuid4().hex[:12]}"
    doc_slug = f"articulo-{uuid4().hex[:12]}"
    site_response = client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={
            "name": "Blog de prueba",
            "slug": site_slug,
            "site_type": "blog",
            "engine_preference": "astro",
            "ga4_measurement_id": "G-ADMIN",
            "metrics_site_slug": f"{site_slug}-prod",
        },
    )

    assert site_response.status_code == 201
    site_id = site_response.json()["id"]
    assert UUID(site_id)

    document_response = client.post(
        f"/api/v1/sites/{site_id}/documents",
        headers=admin_headers,
        json={
            "slug": doc_slug,
            "title": "Artículo de prueba",
            "seo_title": "Título SEO del artículo",
            "seo_desc": "Descripción SEO",
            "blocks_json": [
                {"type": "paragraph", "text": "Introducción"},
                {"type": "h2", "text": "Sección"},
            ],
            "change_summary": "Primera versión",
        },
    )

    assert document_response.status_code == 201
    document_id = document_response.json()["id"]
    assert UUID(document_id)

    updated_doc = client.patch(
        f"/api/v1/documents/{document_id}",
        headers=admin_headers,
        json={
            "title": "Artículo actualizado",
            "blocks_json": [{"type": "paragraph", "text": "Contenido v2"}],
            "change_summary": "Segunda versión",
        },
    )
    assert updated_doc.status_code == 200
    assert updated_doc.json()["title"] == "Artículo actualizado"

    revisions_response = client.get(
        f"/api/v1/documents/{document_id}/revisions", headers=admin_headers
    )
    assert revisions_response.status_code == 200
    revisions = revisions_response.json()
    assert [rev["version"] for rev in revisions] == [1, 2]
    assert revisions[0]["title"] == "Artículo de prueba"
    assert revisions[0]["change_summary"] == "Primera versión"
    assert revisions[1]["title"] == "Artículo actualizado"
    assert revisions[1]["change_summary"] == "Segunda versión"

    snapshot_response = client.get(
        f"/api/v1/documents/{document_id}/ssg-snapshot", headers=admin_headers
    )

    assert snapshot_response.status_code == 200
    snapshot = snapshot_response.json()
    assert snapshot["slug"] == f"{site_slug}--{doc_slug}"
    assert "seo_title" in snapshot["metadata_values"]
    assert snapshot["metadata_values"]["seo_title"] == "Título SEO del artículo"
    assert snapshot["metadata_values"]["seo_desc"] == "Descripción SEO"
    assert snapshot["metadata_values"]["analytics"]["site_slug"] == (
        f"{site_slug}-prod"
    )

    deleted_doc = client.delete(
        f"/api/v1/documents/{document_id}", headers=admin_headers
    )
    assert deleted_doc.status_code == 204
    assert (
        client.get(f"/api/v1/documents/{document_id}", headers=admin_headers).status_code
        == 404
    )


def test_should_enforce_api_key_lifecycle(client, admin_headers):
    created = client.post(
        "/api/v1/api-keys",
        headers=admin_headers,
        json={"name": f"clave-{uuid4().hex[:8]}", "scopes": ["sites:read"]},
    )

    assert created.status_code == 201
    created_body = created.json()
    raw_key = created_body["raw_key"]
    assert raw_key.startswith("cms_")
    assert created_body["key_prefix"] == raw_key[:12]

    listed = client.get("/api/v1/api-keys", headers=admin_headers)

    assert listed.status_code == 200
    assert all("raw_key" not in item for item in listed.json())
    assert all("key_hash" not in item for item in listed.json())

    without_key = client.get("/api/v1/public/sites")

    assert without_key.status_code == 401

    with_key = client.get("/api/v1/public/sites", headers={"X-API-Key": raw_key})

    assert with_key.status_code == 200

    revoked = client.post(
        f"/api/v1/api-keys/{created_body['id']}/revoke", headers=admin_headers
    )

    assert revoked.status_code == 200

    after_revoke = client.get(
        "/api/v1/public/sites", headers={"X-API-Key": raw_key}
    )

    assert after_revoke.status_code == 401


def test_should_write_audit_log_when_admin_creates_site(client, admin_headers):
    site = _create_site(client, admin_headers)

    async def _read_audit_logs():
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(AuditLog).where(
                    AuditLog.action == "SITE_CREATE",
                    AuditLog.resource_id == site["id"],
                )
            )
            return list(result.scalars().all())

    events = asyncio.run(_read_audit_logs())

    assert len(events) == 1
    assert events[0].action == "SITE_CREATE"
    assert events[0].resource_id == site["id"]


def test_should_report_downstream_statuses_on_warmup(client):
    response = client.get("/api/v1/system/warmup")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "degraded"
    assert set(body["services"]) == {"static-sites-generator", "metrics-navigation"}
    assert all(probe["status"] == "error" for probe in body["services"].values())


def test_should_expose_schema_tables_including_document_revisions_and_migrations():
    assert set(Base.metadata.tables) == {
        "users",
        "sites",
        "templates",
        "documents",
        "document_revisions",
        "deployments",
        "integrations",
        "deploy_targets",
        "api_keys",
        "audit_logs",
    }

    versions_dir = Path(__file__).resolve().parents[1] / "alembic" / "versions"
    assert (versions_dir / "0001_initial_schema.py").is_file()
    assert (versions_dir / "0002_document_revisions.py").is_file()


def test_should_support_phase5_frontend_contract_additions(
    client, admin_headers, viewer_headers
):
    site = _create_site(client, admin_headers)
    doc_resp = client.post(
        f"/api/v1/sites/{site['id']}/documents",
        headers=admin_headers,
        json={
            "title": "PUT contract doc",
            "slug": f"put-doc-{uuid4().hex[:8]}",
            "blocks_json": [{"id": "b1", "type": "paragraph", "content": "Inicial"}],
        },
    )
    assert doc_resp.status_code == 201, doc_resp.text
    doc = doc_resp.json()

    put_resp = client.put(
        f"/api/v1/documents/{doc['id']}",
        headers=admin_headers,
        json={"title": "Updated via PUT", "seo_title": "SEO Title", "seo_desc": "SEO Desc"},
    )
    assert put_resp.status_code == 200, put_resp.text
    assert put_resp.json()["title"] == "Updated via PUT"

    warmup_post = client.post("/api/v1/system/warmup")
    assert warmup_post.status_code == 200
    assert "services" in warmup_post.json()

    assert client.get("/api/v1/audit-logs", headers=viewer_headers).status_code == 403
    audit_resp = client.get("/api/v1/audit-logs?limit=20", headers=admin_headers)
    assert audit_resp.status_code == 200, audit_resp.text
    logs = audit_resp.json()
    assert any(item["action"] == "SITE_CREATE" and item["resource_id"] == site["id"] for item in logs)


def test_delete_site_unlinks_templates(client, admin_headers):
    site = _create_site(client, admin_headers)
    tpl_resp = client.post(
        "/api/v1/templates",
        headers=admin_headers,
        json={"name": "Site Linked Template", "target_site_id": site["id"]},
    )
    assert tpl_resp.status_code == 201, tpl_resp.text
    tpl = tpl_resp.json()

    del_resp = client.delete(f"/api/v1/sites/{site['id']}", headers=admin_headers)
    assert del_resp.status_code == 204, del_resp.text

    tpl_after = client.get(f"/api/v1/templates/{tpl['id']}", headers=admin_headers)
    assert tpl_after.status_code == 200, tpl_after.text
    assert tpl_after.json()["target_site_id"] is None
