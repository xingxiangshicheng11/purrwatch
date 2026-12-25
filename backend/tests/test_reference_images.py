from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import authenticate_demo


def test_uploaded_reference_image_can_be_fetched():
    with TestClient(app) as client:
        authenticate_demo(client)
        cats = client.get("/api/cats").json()
        cat_id = cats[0]["id"]
        png = b"\x89PNG\r\n\x1a\n" + b"purrwatch-reference-image-test"
        upload = client.post(
            f"/api/cats/{cat_id}/reference-images",
            files=[("files", ("cat_front.png", png, "image/png"))],
        )
        assert upload.status_code == 200, upload.text
        images = upload.json()["reference_images"]
        assert images, "reference image path should be returned"
        filename = images[-1].split("/")[-1]
        fetched = client.get(f"/api/cats/{cat_id}/reference-images/{filename}")
        assert fetched.status_code == 200
        assert fetched.headers["content-type"].startswith("image/png")
        assert fetched.content == png


def test_reference_image_requires_owner_and_safe_name():
    with TestClient(app) as client:
        authenticate_demo(client)
        cats = client.get("/api/cats").json()
        cat_id = cats[0]["id"]
        anonymous = TestClient(app)
        assert anonymous.get(f"/api/cats/{cat_id}/reference-images/missing.png").status_code == 401
        assert client.get(f"/api/cats/{cat_id}/reference-images/..%2F..%2Fsecret.png").status_code == 404
        assert client.get(f"/api/cats/{cat_id}/reference-images/not-exist.png").status_code == 404
