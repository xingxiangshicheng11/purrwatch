from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.time_utils import BEIJING_TZ
from tests.helpers import authenticate_demo


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["service"] == "PurrWatch"


def test_cameras(client):
    response = client.get("/api/cameras")
    assert response.status_code == 200
    cameras = response.json()
    assert len(cameras) >= 2
    assert {"id", "name", "rtsp_url", "hls_url", "status"}.issubset(cameras[0].keys())


def test_cats_list_and_create(client):
    response = client.get("/api/cats")
    assert response.status_code == 200
    assert len(response.json()) >= 3

    created = client.post(
        "/api/cats",
        json={"name": "测试猫", "breed": "中华田园猫", "age": 2, "weight_kg": 4.0, "reference_images": []},
    )
    assert created.status_code == 201
    cat = created.json()
    assert cat["name"] == "测试猫"
    assert client.get(f"/api/cats/{cat['id']}").status_code == 200


def test_events_and_clip(client):
    response = client.get("/api/events")
    assert response.status_code == 200
    events = response.json()
    assert len(events) >= 4
    assert {"id", "category", "event_type", "start_ts_ms", "end_ts_ms"}.issubset(events[0].keys())

    anomaly = client.get("/api/events", params={"category": "anomaly"})
    assert anomaly.status_code == 200
    assert all(item["category"] == "anomaly" for item in anomaly.json())

    detail = client.get(f"/api/events/{events[0]['id']}")
    assert detail.status_code == 200
    assert detail.json()["id"] == events[0]["id"]

    clip = client.get("/api/events/evt-demo-0001/clip")
    assert clip.status_code == 200
    assert clip.json()["event_id"] == "evt-demo-0001"


def test_telemetry(client):
    latest = client.get("/api/telemetry/latest")
    assert latest.status_code == 200
    assert "temp_c" in latest.json()

    series = client.get("/api/telemetry/series", params={"hours": 24})
    assert series.status_code == 200
    assert len(series.json()) >= 12


def test_recordings(client):
    # 种子不再造录像（只登记 storage 下真实存在的分段），用例自己登记一条再查，
    # 免得在没有录像文件的环境（CI）里依赖演示库状态。
    start_ms = 1798086893127
    created = client.post(
        "/api/recordings",
        json={
            "camera_id": "cam_bowls",
            "file_path": "storage/recordings/cam_bowls/2026-12-24/cam_bowls_20261224_123453.mp4",
            "start_ts_ms": start_ms,
            "end_ts_ms": start_ms + 30_000,
            "size_mb": 2.51,
        },
    )
    assert created.status_code == 201, created.text

    response = client.get("/api/recordings", params={"camera_id": "cam_bowls"})
    assert response.status_code == 200
    recordings = response.json()
    assert len(recordings) >= 1
    date = datetime.fromtimestamp(recordings[0]["start_ts_ms"] / 1000, BEIJING_TZ).strftime("%Y-%m-%d")
    filtered = client.get("/api/recordings", params={"camera_id": "cam_bowls", "date": date})
    assert filtered.status_code == 200
    assert len(filtered.json()) >= 1


def test_devices_authorization_and_command(client):
    devices = client.get("/api/devices")
    assert devices.status_code == 200
    items = devices.json()
    assert len(items) >= 3
    assert "authorized" in items[0]

    device_id = items[0]["id"]
    auth = client.patch(f"/api/devices/{device_id}/authorization", json={"authorized": True})
    assert auth.status_code == 200
    assert auth.json()["authorized"] is True

    command = client.post(f"/api/devices/{device_id}/commands", json={"command": "turn_on", "params": {}})
    assert command.status_code == 201
    assert command.json()["status"] == "success"

    history = client.get(f"/api/devices/{device_id}/commands")
    assert history.status_code == 200
    assert len(history.json()) >= 1

    rules = client.get("/api/auto-rules")
    assert rules.status_code == 200
    assert len(rules.json()) >= 1


def test_alerts(client):
    response = client.get("/api/alerts")
    assert response.status_code == 200
    alerts = response.json()
    assert len(alerts) >= 1
    marked = client.post(f"/api/alerts/{alerts[0]['id']}/read")
    assert marked.status_code == 200
    assert marked.json()["read"] is True
