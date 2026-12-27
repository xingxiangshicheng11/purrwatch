import uuid

import pytest
from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_change_password_validates_and_updates_login(client):
    username = f"pwd-{uuid.uuid4().hex[:8]}"
    old_password = "oldpass123"
    new_password = "newpass456"
    registered = client.post("/api/auth/register", json={"username": username, "password": old_password})
    assert registered.status_code == 201
    token = registered.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    wrong = client.post(
        "/api/auth/password",
        json={"current_password": "wrong-pass", "new_password": new_password},
        headers=headers,
    )
    assert wrong.status_code == 400
    assert "current password" in wrong.json()["detail"]

    too_short = client.post(
        "/api/auth/password",
        json={"current_password": old_password, "new_password": "123"},
        headers=headers,
    )
    assert too_short.status_code == 422

    changed = client.post(
        "/api/auth/password",
        json={"current_password": old_password, "new_password": new_password},
        headers=headers,
    )
    assert changed.status_code == 200
    assert changed.json()["status"] == "ok"
    assert client.get("/api/auth/me", headers=headers).status_code == 401

    old_login = client.post("/api/auth/login", json={"username": username, "password": old_password})
    assert old_login.status_code == 401
    new_login = client.post("/api/auth/login", json={"username": username, "password": new_password})
    assert new_login.status_code == 200
    new_headers = {"Authorization": f"Bearer {new_login.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=new_headers).status_code == 200
