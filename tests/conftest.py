import io
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ADMIN_EMAIL = "admin@test.org"
ADMIN_PASSWORD = "AdminPassword123"
NEW_PASSWORD = "Sup3rSecretPass!"


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    # Must be set before the app package is imported (config reads the environment on import).
    os.environ["ANNOT_DATA_DIR"] = str(tmp_path_factory.mktemp("data"))
    os.environ["ANNOT_ADMIN_EMAIL"] = ADMIN_EMAIL
    os.environ["ANNOT_ADMIN_PASSWORD"] = ADMIN_PASSWORD
    os.environ["ANNOT_SECRET_KEY"] = "test-secret-key-0123456789abcdef0123456789abcdef"

    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def sign_in(client, email: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


@pytest.fixture(scope="session")
def admin_token(client):
    """Admin signs in once and changes the bootstrap password, as the real first-run flow requires."""
    token = sign_in(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    res = client.post("/api/auth/change-password", headers=bearer(token),
                      json={"current_password": ADMIN_PASSWORD, "new_password": NEW_PASSWORD})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def make_user(client, admin_token: str, email: str, **profile) -> dict:
    body = {"email": email, "password": NEW_PASSWORD, "full_name": profile.pop("full_name", "Test Person"), **profile}
    res = client.post("/api/users", headers=bearer(admin_token), json=body)
    assert res.status_code == 201, res.text
    return res.json()


def login_after_first_change(client, email: str) -> str:
    """Users created by an admin get a temporary password first; this performs the forced change."""
    temp = sign_in(client, email, NEW_PASSWORD)
    res = client.post("/api/auth/change-password", headers=bearer(temp),
                      json={"current_password": NEW_PASSWORD, "new_password": "Own" + NEW_PASSWORD})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def png_bytes(seed: int = 0) -> bytes:
    # Minimal PNG-looking payload; content only needs to be distinct for the duplicate check.
    return b"\x89PNG\r\n\x1a\n" + seed.to_bytes(4, "big") + b"x" * 64


def upload(client, token: str, project_id: int, files: list[tuple[str, bytes]]):
    multipart = [("files", (name, io.BytesIO(data), "application/octet-stream")) for name, data in files]
    return client.post(f"/api/projects/{project_id}/items", headers=bearer(token), files=multipart)
