import asyncio
import json
import os
from uuid import UUID, uuid4

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.core.crypto import decrypt_secret
from app.db.models import AuditLog, Integration
from app.db.session import AsyncSessionLocal
from app.main import app
from app.modules.analytics.adapters import HttpxUptimeProbeAdapter
from app.modules.analytics.metrics_proxy import HttpxMetricsClient
from app.modules.analytics.router import (
    get_analytics_google_oauth,
    get_ga4_adapter,
    get_gsc_adapter,
    get_metrics_client,
    get_uptime_probe,
)
from app.modules.integrations.google_metrics import (
    GoogleAnalyticsAdapter,
    SearchConsoleAdapter,
)
from app.modules.integrations.google_oauth import GoogleOAuthClient
from app.modules.integrations.router import get_google_oauth_client


def test_google_oauth_encrypts_tokens_forbids_viewer_and_revokes_cleanly(
    client, admin_headers, viewer_headers
):
    assert (
        client.get(
            "/api/v1/integrations/google/authorize", headers=viewer_headers
        ).status_code
        == 403
    )
    assert client.get("/api/v1/integrations/google/authorize").status_code == 401

    revoked_tokens: list[str] = []

    def oauth_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/token":
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.test_access_token",
                    "refresh_token": "1//test_refresh_token",
                    "expires_in": 3600,
                    "scope": "https://www.googleapis.com/auth/analytics.readonly https://www.googleapis.com/auth/webmasters.readonly",
                },
            )
        if request.url.path == "/revoke":
            revoked_tokens.append(str(request.url.params.get("token")))
            return httpx.Response(200)
        return httpx.Response(404)

    oauth_client = GoogleOAuthClient(
        get_settings(), transport=httpx.MockTransport(oauth_handler)
    )
    app.dependency_overrides[get_google_oauth_client] = lambda: oauth_client
    try:
        auth_res = client.get(
            "/api/v1/integrations/google/authorize?state=fixed-state",
            headers=admin_headers,
        )
        assert auth_res.status_code == 200, auth_res.text
        assert "accounts.google.com/o/oauth2/v2/auth" in auth_res.json()["authorization_url"]
        assert auth_res.json()["state"] == "fixed-state"

        cb_res = client.post(
            "/api/v1/integrations/google/callback",
            headers=admin_headers,
            json={"code": "oauth-code-123"},
        )
        assert cb_res.status_code == 200, cb_res.text
        cb_body = cb_res.json()
        assert cb_body["provider"] == "google"
        assert cb_body["has_access_token"] is True
        assert cb_body["has_refresh_token"] is True
        assert "ya29.test_access_token" not in json.dumps(cb_body)
        assert "1//test_refresh_token" not in json.dumps(cb_body)

        integ_id = cb_body["id"]

        async def _verify_encrypted():
            async with AsyncSessionLocal() as db:
                row = await db.get(Integration, UUID(integ_id))
                audits = await db.execute(
                    select(AuditLog).where(
                        AuditLog.action == "GOOGLE_OAUTH_CONNECTED",
                        AuditLog.resource_id == integ_id,
                    )
                )
                return row, list(audits.scalars().all())

        stored, audit_rows = asyncio.run(_verify_encrypted())
        assert stored is not None
        assert stored.encrypted_access_token.startswith("v1:")
        assert stored.encrypted_refresh_token.startswith("v1:")
        assert decrypt_secret(stored.encrypted_access_token) == "ya29.test_access_token"
        assert decrypt_secret(stored.encrypted_refresh_token) == "1//test_refresh_token"
        assert len(audit_rows) == 1

        rev_res = client.delete(
            "/api/v1/integrations/google", headers=admin_headers
        )
        assert rev_res.status_code == 204
        assert revoked_tokens == ["1//test_refresh_token"]
    finally:
        app.dependency_overrides.pop(get_google_oauth_client, None)


def test_site_analytics_and_document_metrics_separate_sources_and_degrade_cleanly(
    client, admin_headers, viewer_headers
):
    site_slug = f"analytics-site-{uuid4().hex[:8]}"
    site = client.post(
        "/api/v1/sites",
        headers=admin_headers,
        json={
            "name": "Analytics Site",
            "slug": site_slug,
            "site_type": "blog",
            "engine_preference": "astro",
            "live_url": "https://acme.github.io/analytics/",
            "metrics_site_slug": site_slug,
        },
    ).json()

    doc = client.post(
        f"/api/v1/sites/{site['id']}/documents",
        headers=admin_headers,
        json={
            "slug": "art-metricas",
            "title": "Artículo de Métricas",
            "blocks_json": [{"type": "paragraph", "text": "Hola"}],
        },
    ).json()

    # Bind GA4 and GSC properties to the site
    bind = client.post(
        f"/api/v1/integrations/google/sites/{site['id']}",
        headers=admin_headers,
        json={
            "ga4_measurement_id": "G-XYZ123",
            "ga4_property_id": "123456789",
            "gsc_site_url": "https://acme.github.io/analytics/",
        },
    )
    assert bind.status_code == 200
    assert bind.json()["ga4_property_id"] == "123456789"

    metrics_headers_seen: list[str | None] = []

    def metrics_handler(request: httpx.Request) -> httpx.Response:
        metrics_headers_seen.append(request.headers.get("x-internal-key"))
        if request.url.path == f"/api/v1/sites/{site_slug}/metrics":
            return httpx.Response(
                200,
                json={
                    "site_slug": site_slug,
                    "source": "beacon",
                    "provenance": {"source": "beacon", "channel": "BEACON"},
                    "views_total": 42,
                    "sessions_total": 30,
                    "unique_visitors": 25,
                    "avg_dwell_time_sec": 75,
                    "bounce_rate_bp": 2000,
                    "top_pages": [{"path": "/posts/art-metricas", "views": 42}],
                    "daily_series": [{"date": "2026-11-28", "views": 42, "sessions": 30}],
                    "agent_traffic": {
                        "source": "edge_agents",
                        "total_visits": 3,
                        "by_category": {"ASISTENTE": 3},
                        "top_agents": [],
                    },
                },
            )
        if request.url.path == f"/api/v1/documents/{doc['id']}/metrics":
            return httpx.Response(
                200,
                json={
                    "document_id": doc["id"],
                    "site_slug": site_slug,
                    "source": "beacon",
                    "provenance": {"source": "beacon", "channel": "BEACON"},
                    "views_total": 42,
                    "unique_visitors": 25,
                    "sessions_total": 30,
                    "avg_dwell_time_sec": 75,
                    "bounce_rate_bp": 2000,
                },
            )
        return httpx.Response(404)

    def ga4_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(":runReport"):
            return httpx.Response(
                200,
                json={
                    "rows": [
                        {
                            "dimensionValues": [{"value": "20261128"}],
                            "metricValues": [
                                {"value": "100"},
                                {"value": "80"},
                                {"value": "140"},
                            ],
                        }
                    ]
                },
            )
        if request.url.path.endswith(":runRealtimeReport"):
            return httpx.Response(
                200, json={"rows": [{"metricValues": [{"value": "7"}]}]}
            )
        return httpx.Response(404)

    def gsc_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "rows": [
                    {
                        "keys": ["fork cms astro"],
                        "clicks": 18,
                        "impressions": 300,
                        "ctr": 0.06,
                        "position": 4.2,
                    }
                ]
            },
        )

    def uptime_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="OK")

    settings = get_settings()
    app.dependency_overrides[get_metrics_client] = lambda: HttpxMetricsClient(
        settings, transport=httpx.MockTransport(metrics_handler)
    )
    app.dependency_overrides[get_ga4_adapter] = lambda: GoogleAnalyticsAdapter(
        transport=httpx.MockTransport(ga4_handler)
    )
    app.dependency_overrides[get_gsc_adapter] = lambda: SearchConsoleAdapter(
        transport=httpx.MockTransport(gsc_handler)
    )
    app.dependency_overrides[get_uptime_probe] = lambda: HttpxUptimeProbeAdapter(
        transport=httpx.MockTransport(uptime_handler)
    )
    app.dependency_overrides[get_analytics_google_oauth] = lambda: GoogleOAuthClient(
        settings
    )
    app.dependency_overrides[get_google_oauth_client] = lambda: GoogleOAuthClient(
        settings,
        transport=httpx.MockTransport(
            lambda _req: httpx.Response(
                200,
                json={
                    "access_token": "ya29.analytics_token",
                    "refresh_token": "1//refresh_analytics",
                    "expires_in": 3600,
                    "scope": "https://www.googleapis.com/auth/analytics.readonly",
                },
            )
        ),
    )

    try:
        # 1) Before Google OAuth is connected: graceful degradation on GA4/GSC, beacon & uptime still work
        assert client.get(f"/api/v1/sites/{site['id']}/analytics").status_code == 401
        degraded = client.get(
            f"/api/v1/sites/{site['id']}/analytics", headers=viewer_headers
        )
        assert degraded.status_code == 200, degraded.text
        d_body = degraded.json()
        assert d_body["beacon"]["source"] == "beacon"
        assert d_body["beacon"]["views_total"] == 42
        assert d_body["ga4"]["source"] == "ga4"
        assert d_body["ga4"]["status"] == "not_connected"
        assert d_body["gsc"]["source"] == "gsc"
        assert d_body["gsc"]["status"] == "not_connected"
        assert d_body["uptime"]["source"] == "uptime"
        assert d_body["uptime"]["status"] == "ok"

        # 2) Connect Google OAuth and verify all 4 separated blocks
        client.post(
            "/api/v1/integrations/google/callback",
            headers=admin_headers,
            json={"code": "google-auth-code"},
        )
        full_res = client.get(
            f"/api/v1/sites/{site['id']}/analytics", headers=viewer_headers
        )
        assert full_res.status_code == 200, full_res.text
        f_body = full_res.json()
        # BR-01 & BR-02: separate blocks, explicit source, never summed (beacon=42 vs ga4.screen_page_views=140)
        assert f_body["beacon"]["source"] == "beacon"
        assert f_body["beacon"]["views_total"] == 42
        assert f_body["ga4"]["source"] == "ga4"
        assert f_body["ga4"]["status"] == "ok"
        assert f_body["ga4"]["screen_page_views"] == 140
        assert f_body["ga4"]["realtime_active_users"] == 7
        assert f_body["gsc"]["source"] == "gsc"
        assert f_body["gsc"]["status"] == "ok"
        assert f_body["gsc"]["clicks"] == 18
        assert f_body["uptime"]["source"] == "uptime"
        assert f_body["uptime"]["status_code"] == 200

        # 3) Document metrics proxy
        doc_res = client.get(
            f"/api/v1/documents/{doc['id']}/metrics", headers=viewer_headers
        )
        assert doc_res.status_code == 200, doc_res.text
        doc_body = doc_res.json()
        assert doc_body["source"] == "beacon"
        assert doc_body["views_total"] == 42
        assert doc_body["provenance"]["source"] == "beacon"
    finally:
        for dep in (
            get_metrics_client,
            get_ga4_adapter,
            get_gsc_adapter,
            get_uptime_probe,
            get_analytics_google_oauth,
            get_google_oauth_client,
        ):
            app.dependency_overrides.pop(dep, None)

    assert metrics_headers_seen
    assert all(
        key == os.environ["INTERNAL_SERVICE_KEY"] for key in metrics_headers_seen
    )
