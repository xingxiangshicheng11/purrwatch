import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app import mqtt_client
from app.database import SessionLocal, init_db
from app.main import app
from app.models import Camera, Cat
from app.services import ingest
from app.services.tracking import clear_latest_tracking, get_latest_tracking
from tests.helpers import authenticate_demo, demo_user_id


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


@pytest.fixture
def tracking_env():
    camera_id = f"test-track-cam-{uuid.uuid4().hex[:8]}"
    cat_name = f"测试猫-{uuid.uuid4().hex[:6]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        db.add(
            Camera(
                id=camera_id,
                owner_id=owner_id,
                name="跟踪测试摄像头",
                location="测试区域",
                rtsp_url=None,
                hls_url=None,
                status="online",
                created_ts_ms=now,
            )
        )
        cat = Cat(
            owner_id=owner_id,
            name=cat_name,
            breed=None,
            age=None,
            weight_kg=None,
            reference_images=[],
            created_ts_ms=now,
        )
        db.add(cat)
        db.commit()
        db.refresh(cat)
        cat_id = cat.id
    yield camera_id, cat_id, cat_name
    clear_latest_tracking(camera_id)
    with SessionLocal() as db:
        cat = db.get(Cat, cat_id)
        if cat is not None:
            db.delete(cat)
        camera = db.get(Camera, camera_id)
        if camera is not None:
            db.delete(camera)
        db.commit()


def _tracking_payload(camera_id: str, cat_id: int, now: int) -> dict:
    return {
        "camera_id": camera_id,
        "ts_ms": now,
        "frame_width": 1920,
        "frame_height": 1080,
        "detections": [
            {
                "track_id": 12,
                "bbox": [0.1, 0.2, 0.3, 0.4],
                "cat_id": str(cat_id),
                "cat_name": "不应显示的名字",
                "identity": "confirmed",
                "confidence": 0.86,
            },
            {
                "track_id": "track-b",
                "bbox": [0.5, 0.5, 0.2, 0.3],
                "cat_id": str(cat_id),
                "identity": "uncertain",
                "confidence": 0.4,
            },
            {
                "track_id": 99,
                "bbox": [2.0, 0.0, 0.1, 0.1],
                "cat_id": "bad",
                "identity": "confirmed",
                "confidence": 0.9,
            },
        ],
    }


def test_ingest_tracking_resolves_confirmed_identity_and_falls_back(client, tracking_env):
    camera_id, cat_id, cat_name = tracking_env
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        result = ingest.ingest_ai_tracking(db, _tracking_payload(camera_id, cat_id, now))
    assert result is not None
    assert result["camera_id"] == camera_id
    assert result["frame_width"] == 1920
    assert result["frame_height"] == 1080
    assert len(result["detections"]) == 2
    first, second = result["detections"]
    assert first["track_id"] == 12
    assert first["bbox"] == [0.1, 0.2, 0.3, 0.4]
    assert first["cat_id"] == str(cat_id)
    assert first["cat_name"] == cat_name
    assert first["identity"] == "confirmed"
    assert second["cat_id"] is None
    assert second["cat_name"] is None
    assert second["identity"] == "uncertain"

    response = client.get(f"/api/cameras/{camera_id}/tracking")
    assert response.status_code == 200
    body = response.json()
    assert body["camera_id"] == camera_id
    assert body["stale"] is False
    assert len(body["detections"]) == 2
    assert body["detections"][0]["cat_id"] == str(cat_id)
    assert body["detections"][0]["cat_name"] == cat_name
    assert body["detections"][0]["identity"] == "confirmed"


def test_ingest_tracking_cat_only_mode_ignores_identity(client, tracking_env, monkeypatch):
    camera_id, cat_id, _ = tracking_env
    monkeypatch.setattr(ingest.app_settings, "ai_identity_mode", "cat_only")
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        result = ingest.ingest_ai_tracking(db, _tracking_payload(camera_id, cat_id, now))
    assert result is not None
    first = result["detections"][0]
    assert first["cat_id"] is None
    assert first["cat_name"] is None
    assert first["identity"] == "uncertain"


def test_tracking_empty_clear_stale_and_unknown_camera(client, tracking_env):
    camera_id, cat_id, _ = tracking_env
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        ingest.ingest_ai_tracking(db, _tracking_payload(camera_id, cat_id, now))
        cleared = ingest.ingest_ai_tracking(
            db,
            {"camera_id": camera_id, "ts_ms": now, "frame_width": 1920, "frame_height": 1080, "detections": []},
        )
        assert cleared is not None
        assert cleared["detections"] == []
    response = client.get(f"/api/cameras/{camera_id}/tracking")
    assert response.status_code == 200
    assert response.json()["detections"] == []
    assert response.json()["stale"] is False

    stale_ts = now - 10_000
    with SessionLocal() as db:
        ingest.ingest_ai_tracking(db, _tracking_payload(camera_id, cat_id, stale_ts))
    stale_response = client.get(f"/api/cameras/{camera_id}/tracking")
    assert stale_response.status_code == 200
    stale_body = stale_response.json()
    assert stale_body["stale"] is True
    assert stale_body["detections"] == []
    assert stale_body["ts_ms"] == stale_ts

    missing = client.get("/api/cameras/missing-tracking-camera/tracking")
    assert missing.status_code == 404

    with SessionLocal() as db:
        assert ingest.ingest_ai_tracking(db, {"camera_id": "missing-tracking-camera", "detections": []}) is None
        assert ingest.ingest_ai_tracking(db, {"camera_id": camera_id}) is None
        assert ingest.ingest_ai_tracking(db, {"camera_id": camera_id, "detections": "invalid"}) is None
    assert get_latest_tracking(camera_id) is not None


def test_tracking_mqtt_dispatch_and_snapshot(client, tracking_env, monkeypatch):
    camera_id, cat_id, cat_name = tracking_env
    now = int(time.time() * 1000)
    published: list[dict] = []

    def fake_broadcast(message: dict, user_id: int | None = None) -> None:
        published.append(message)

    monkeypatch.setattr(ingest.manager, "broadcast_sync", fake_broadcast)
    payload = {
        "ts_ms": now,
        "frame_width": 1280,
        "frame_height": 720,
        "detections": [
            {
                "track_id": 7,
                "bbox": [0.2, 0.3, 0.25, 0.35],
                "cat_id": str(cat_id),
                "identity": "confirmed",
                "confidence": 0.9,
            }
        ],
    }
    mqtt_client._dispatch(f"pet/ai/{camera_id}/tracking", payload)
    assert any(message.get("type") == "tracking" for message in published)
    tracking_message = next(message for message in published if message.get("type") == "tracking")
    assert tracking_message["data"]["camera_id"] == camera_id
    assert tracking_message["data"]["detections"][0]["cat_id"] == str(cat_id)
    assert tracking_message["data"]["detections"][0]["cat_name"] == cat_name
    assert tracking_message["data"]["detections"][0]["identity"] == "confirmed"

    response = client.get(f"/api/cameras/{camera_id}/tracking")
    assert response.status_code == 200
    assert response.json()["detections"][0]["cat_id"] == str(cat_id)
    assert response.json()["detections"][0]["cat_name"] == cat_name
    assert response.json()["detections"][0]["identity"] == "confirmed"
    assert response.json()["frame_width"] == 1280
