import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app import mqtt_client
from app.database import SessionLocal
from app.main import app
from app.models import Camera, ROIConfig
from tests.helpers import authenticate_demo, demo_user_id


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


@pytest.fixture
def temp_camera():
    camera_id = f"test-roi-cam-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        db.add(
            Camera(
                id=camera_id,
                owner_id=owner_id,
                name="ROI测试摄像头",
                location="测试区域",
                rtsp_url=None,
                hls_url=None,
                status="online",
                created_ts_ms=now,
            )
        )
        db.commit()
    yield camera_id
    with SessionLocal() as db:
        db.query(ROIConfig).filter(ROIConfig.camera_id == camera_id).delete(synchronize_session=False)
        camera = db.get(Camera, camera_id)
        if camera is not None:
            db.delete(camera)
        db.commit()


def test_save_roi_publishes_mqtt(client, temp_camera, monkeypatch):
    published: list[tuple[str, dict]] = []

    def fake_publish(topic: str, payload: dict) -> bool:
        published.append((topic, payload))
        return True

    monkeypatch.setattr(mqtt_client, "publish_message", fake_publish)
    zones = {
        "food": [0.1, 0.2, 0.3, 0.4],
        "water": [0.5, 0.2, 0.3, 0.4],
        "forbidden": [[0.0, 0.0, 0.1, 0.1]],
    }
    response = client.put("/api/settings/roi", json={"camera_id": temp_camera, "zones": zones})
    assert response.status_code == 200
    body = response.json()
    assert body["camera_id"] == temp_camera
    assert body["zones"] == zones

    assert len(published) == 1
    topic, payload = published[0]
    assert topic == f"pet/ai/{temp_camera}/config/roi"
    assert payload["camera_id"] == temp_camera
    assert payload["zones"] == zones
    assert payload["updated_ts_ms"] == body["updated_ts_ms"]
    assert isinstance(payload["ts_ms"], int) and payload["ts_ms"] > 0

    stored = client.get("/api/settings/roi", params={"camera_id": temp_camera})
    assert stored.status_code == 200
    assert stored.json()["zones"] == zones


def test_save_roi_succeeds_when_mqtt_publish_fails(client, temp_camera, monkeypatch):
    monkeypatch.setattr(mqtt_client, "publish_message", lambda topic, payload: False)
    zones = {"food": [0.2, 0.2, 0.2, 0.2], "water": [], "forbidden": []}
    response = client.put("/api/settings/roi", json={"camera_id": temp_camera, "zones": zones})
    assert response.status_code == 200
    assert response.json()["zones"] == zones
    stored = client.get("/api/settings/roi", params={"camera_id": temp_camera})
    assert stored.status_code == 200
    assert stored.json()["zones"] == zones


def test_save_roi_succeeds_when_mqtt_publish_raises(client, temp_camera, monkeypatch):
    def broken_publish(topic: str, payload: dict) -> bool:
        raise RuntimeError("broker down")

    monkeypatch.setattr(mqtt_client, "publish_message", broken_publish)
    zones = {"food": [0.3, 0.3, 0.2, 0.2], "water": [], "forbidden": []}
    response = client.put("/api/settings/roi", json={"camera_id": temp_camera, "zones": zones})
    assert response.status_code == 200
    assert response.json()["zones"] == zones


def test_unknown_camera_roi_does_not_publish(client, monkeypatch):
    published: list[tuple[str, dict]] = []
    monkeypatch.setattr(
        mqtt_client,
        "publish_message",
        lambda topic, payload: published.append((topic, payload)) or True,
    )
    response = client.put(
        "/api/settings/roi",
        json={"camera_id": f"missing-camera-{uuid.uuid4().hex[:8]}", "zones": {}},
    )
    assert response.status_code == 404
    assert published == []
