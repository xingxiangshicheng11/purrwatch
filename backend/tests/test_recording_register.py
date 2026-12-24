import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal, init_db
from app.main import app
from app.models import Camera, ControlCommand, Device, Recording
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
def camera_row():
    camera_id = f"test-reg-cam-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        db.add(
            Camera(
                id=camera_id,
                owner_id=owner_id,
                name="录像入库测试摄像头",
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
        db.query(Recording).filter(Recording.camera_id == camera_id).delete(synchronize_session=False)
        camera = db.get(Camera, camera_id)
        if camera is not None:
            db.delete(camera)
        db.commit()


def test_register_recording_creates_and_is_idempotent(client, tmp_path, monkeypatch, camera_row):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    now = int(time.time() * 1000)
    relative_path = f"storage/recordings/{camera_row}/2026-12-24/{camera_row}_120000.mp4"
    file_path = tmp_path / "recordings" / camera_row / "2026-12-24" / f"{camera_row}_120000.mp4"
    file_path.parent.mkdir(parents=True)
    file_path.write_bytes(b"x" * 2048)

    response = client.post(
        "/api/recordings",
        json={
            "camera_id": camera_row,
            "file_path": relative_path,
            "start_ts_ms": now - 120_000,
            "end_ts_ms": now,
            "status": "ready",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["camera_id"] == camera_row
    assert body["file_path"] == relative_path
    assert body["available"] is True
    assert body["play_url"] == f"/api/recordings/{body['id']}/file"
    assert body["size_mb"] == 0.0

    updated = client.post(
        "/api/recordings",
        json={
            "camera_id": camera_row,
            "file_path": relative_path,
            "start_ts_ms": now - 120_000,
            "end_ts_ms": now,
            "size_mb": 2.5,
            "status": "ready",
        },
    )
    assert updated.status_code == 201
    assert updated.json()["id"] == body["id"]
    assert updated.json()["size_mb"] == 2.5

    with SessionLocal() as db:
        count = db.query(Recording).filter(Recording.camera_id == camera_row).count()
        assert count == 1

    listed = client.get("/api/recordings", params={"camera_id": camera_row})
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()] == [body["id"]]


def test_register_recording_validates_camera_time_and_path(client, tmp_path, monkeypatch, camera_row):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    now = int(time.time() * 1000)
    (tmp_path / "clips").mkdir()
    (tmp_path / "clips" / "not-recording.mp4").write_bytes(b"x")

    unknown_camera = client.post(
        "/api/recordings",
        json={
            "camera_id": f"missing-{uuid.uuid4().hex[:8]}",
            "file_path": f"storage/recordings/missing/{now}.mp4",
            "start_ts_ms": now - 1000,
            "end_ts_ms": now,
        },
    )
    assert unknown_camera.status_code == 404

    bad_time = client.post(
        "/api/recordings",
        json={
            "camera_id": camera_row,
            "file_path": f"storage/recordings/{camera_row}/{now}.mp4",
            "start_ts_ms": now,
            "end_ts_ms": now,
        },
    )
    assert bad_time.status_code == 422

    bad_path = client.post(
        "/api/recordings",
        json={
            "camera_id": camera_row,
            "file_path": "storage/clips/not-recording.mp4",
            "start_ts_ms": now - 1000,
            "end_ts_ms": now,
        },
    )
    assert bad_path.status_code == 422

    escaped_path = client.post(
        "/api/recordings",
        json={
            "camera_id": camera_row,
            "file_path": "storage/recordings/../../clips/not-recording.mp4",
            "start_ts_ms": now - 1000,
            "end_ts_ms": now,
        },
    )
    assert escaped_path.status_code == 422

    with SessionLocal() as db:
        assert db.query(Recording).filter(Recording.camera_id == camera_row).count() == 0


def test_dispenser_device_seeded_and_command_supported(client):
    devices = client.get("/api/devices")
    assert devices.status_code == 200
    by_id = {item["id"]: item for item in devices.json()}
    assert "dispenser_01" in by_id
    dispenser = by_id["dispenser_01"]
    assert dispenser["device_type"] == "water_fountain"
    assert dispenser["name"] == "智能饮水机"
    assert dispenser["authorized"] is False

    before = int(time.time() * 1000)
    response = client.post(
        "/api/devices/dispenser_01/commands",
        json={"command": "dispense_water", "params": {"amount_ml": 100}},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "success"
    assert response.json()["command"] == "dispense_water"

    with SessionLocal() as db:
        device = db.get(Device, "dispenser_01")
        assert device is not None
        assert device.state.get("last_dispense_ml") == 100
        device.state = {"power": "on", "last_dispense_ml": 0}
        db.query(ControlCommand).filter(
            ControlCommand.device_id == "dispenser_01",
            ControlCommand.issued_ts_ms >= before,
        ).delete(synchronize_session=False)
        db.commit()
