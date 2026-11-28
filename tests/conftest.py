import os
import tempfile
from pathlib import Path
from uuid import uuid4

_DB_DIR = Path(tempfile.mkdtemp(prefix="cms_core_tests_"))
_DB_DIR.mkdir(parents=True, exist_ok=True)
_DB_PATH = (_DB_DIR / "cms_core_test.db").as_posix()

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{_DB_PATH}")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-change-me-32-bytes-min")
os.environ.setdefault("ENCRYPTION_KEY", "0123456789abcdef" * 4)
os.environ.setdefault("INTERNAL_SERVICE_KEY", "test-internal-key")
os.environ.setdefault("SEED_ADMIN_EMAIL", "admin@test.local")
os.environ.setdefault("SEED_ADMIN_PASSWORD", "AdminPass123!")
os.environ.setdefault("SEED_ADMIN_FULL_NAME", "Test Admin")
os.environ.setdefault("DEV_BEACON_KEY", "pk_test_beacon_key")
os.environ.setdefault("SSG_BASE_URL", "http://127.0.0.1:9")
os.environ.setdefault("METRICS_BASE_URL", "http://127.0.0.1:9")
os.environ.setdefault("GITHUB_WEBHOOK_SECRET", "test-github-webhook-secret")
os.environ.setdefault("GOOGLE_CLIENT_ID", "test-google-client-id")
os.environ.setdefault("GOOGLE_CLIENT_SECRET", "test-google-client-secret")

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def admin_headers(client):
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": os.environ["SEED_ADMIN_EMAIL"],
            "password": os.environ["SEED_ADMIN_PASSWORD"],
        },
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture
def viewer_headers(client, admin_headers):
    email = f"viewer-{uuid4().hex}@test.local"
    password = "ViewerPass123!"
    created = client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={
            "email": email,
            "full_name": "Test Viewer",
            "password": password,
            "role": "viewer",
        },
    )
    assert created.status_code == 201, created.text
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
