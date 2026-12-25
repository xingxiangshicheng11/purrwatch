import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import init_db
from app.main import app
from tests.helpers import authenticate_demo


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    return tmp_path


def _create_cat(client: TestClient) -> int:
    response = client.post(
        "/api/cats",
        json={"name": f"参考图测试猫-{uuid.uuid4().hex[:6]}", "reference_images": []},
    )
    assert response.status_code == 201
    return int(response.json()["id"])


def test_reference_image_upload_read_and_delete(client):
    cat_id = _create_cat(client)
    try:
        uploaded = client.post(
            f"/api/cats/{cat_id}/reference-images",
            files=[
                ("files", ("a.jpg", b"fake-jpeg-data", "image/jpeg")),
                ("files", ("b.png", b"fake-png-data", "image/png")),
            ],
        )
        assert uploaded.status_code == 200
        refs = uploaded.json()["reference_images"]
        assert len(refs) == 2

        first_name = Path(refs[0]).name
        image = client.get(f"/api/cats/{cat_id}/reference-images/{first_name}")
        assert image.status_code == 200
        assert image.content == b"fake-jpeg-data"
        assert image.headers["content-type"].startswith("image/jpeg")

        deleted = client.delete(f"/api/cats/{cat_id}/reference-images/{first_name}")
        assert deleted.status_code == 200
        assert len(deleted.json()["reference_images"]) == 1

        assert client.get(f"/api/cats/{cat_id}/reference-images/{first_name}").status_code == 404
        assert client.delete(f"/api/cats/{cat_id}/reference-images/{first_name}").status_code == 404
    finally:
        client.delete(f"/api/cats/{cat_id}")


def test_reference_image_isolation_and_security(client):
    cat_id = _create_cat(client)
    try:
        uploaded = client.post(
            f"/api/cats/{cat_id}/reference-images",
            files=[("files", ("cat.jpg", b"jpeg-data", "image/jpeg"))],
        )
        assert uploaded.status_code == 200
        filename = Path(uploaded.json()["reference_images"][0]).name

        assert client.get(f"/api/cats/{cat_id}/reference-images/missing.jpg").status_code == 404
        assert client.get(f"/api/cats/{cat_id}/reference-images/..%2Fsecret.jpg").status_code in {404, 422}

        username = f"ref-other-{uuid.uuid4().hex[:8]}"
        registered = client.post("/api/auth/register", json={"username": username, "password": "pass123456"})
        assert registered.status_code == 201
        other_headers = {"Authorization": f"Bearer {registered.json()['access_token']}"}
        response = client.get(f"/api/cats/{cat_id}/reference-images/{filename}", headers=other_headers)
        assert response.status_code == 404
        assert (
            client.delete(f"/api/cats/{cat_id}/reference-images/{filename}", headers=other_headers).status_code == 404
        )
    finally:
        client.delete(f"/api/cats/{cat_id}")


def test_unlisted_file_in_reference_folder_is_not_served(client, isolated_storage):
    cat_id = _create_cat(client)
    try:
        stray = isolated_storage / "reference_images" / str(cat_id) / "stray.jpg"
        stray.parent.mkdir(parents=True, exist_ok=True)
        stray.write_bytes(b"not-in-db")
        response = client.get(f"/api/cats/{cat_id}/reference-images/stray.jpg")
        assert response.status_code == 404
    finally:
        client.delete(f"/api/cats/{cat_id}")
