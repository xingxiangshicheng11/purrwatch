import time
import uuid

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import settings
from app.database import SessionLocal, init_db
from app.main import app
from app.models import (
    ActivityRecord,
    Alert,
    AppSetting,
    AutoRule,
    Camera,
    Cat,
    ControlCommand,
    Device,
    DeviceAuthorization,
    DeviceLimit,
    Event,
    Recording,
    ROIConfig,
    SensorNode,
    SensorReading,
    User,
)


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def created_users():
    user_ids: list[int] = []
    yield user_ids
    with SessionLocal() as db:
        device_ids = (
            [device_id for (device_id,) in db.query(Device.id).filter(Device.owner_id.in_(user_ids)).all()]
            if user_ids
            else []
        )
        if device_ids:
            db.query(DeviceAuthorization).filter(DeviceAuthorization.device_id.in_(device_ids)).delete(
                synchronize_session=False
            )
            db.query(DeviceLimit).filter(DeviceLimit.device_id.in_(device_ids)).delete(synchronize_session=False)
        for model in (
            Cat,
            Camera,
            Device,
            SensorNode,
            SensorReading,
            Event,
            ActivityRecord,
            Recording,
            Alert,
            ControlCommand,
            AutoRule,
            ROIConfig,
        ):
            if user_ids:
                db.query(model).filter(model.owner_id.in_(user_ids)).delete(synchronize_session=False)
        for user_id in user_ids:
            row = db.get(AppSetting, f"user:{user_id}")
            if row is not None:
                db.delete(row)
            user = db.get(User, user_id)
            if user is not None:
                db.delete(user)
        db.commit()


def _register(client: TestClient, prefix: str, created_users: list[int]):
    username = f"{prefix}-{uuid.uuid4().hex[:8]}"
    response = client.post(
        "/api/auth/register",
        json={"username": username, "password": "pass123456"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    created_users.append(body["user"]["id"])
    return body["access_token"], body["user"]["id"], username


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_auth_register_login_and_protection(client, created_users):
    assert client.get("/api/cats").status_code == 401
    assert client.get("/api/cats", params={"token": "bad-token"}).status_code == 401

    token, user_id, username = _register(client, "auth", created_users)
    duplicate = client.post(
        "/api/auth/register",
        json={"username": username, "password": "pass123456"},
    )
    assert duplicate.status_code == 409
    bad_login = client.post(
        "/api/auth/login",
        json={"username": username, "password": "wrong-password"},
    )
    assert bad_login.status_code == 401
    login = client.post(
        "/api/auth/login",
        json={"username": username, "password": "pass123456"},
    )
    assert login.status_code == 200
    me = client.get("/api/auth/me", headers=_headers(token))
    assert me.status_code == 200
    assert me.json()["id"] == user_id
    assert me.json()["username"] == username

    query_token = client.get("/api/cats", params={"token": token})
    assert query_token.status_code == 200
    assert query_token.json() == []

    demo_login = client.post(
        "/api/auth/login",
        json={"username": "demo", "password": "demo123456"},
    )
    assert demo_login.status_code == 200
    demo_token = demo_login.json()["access_token"]
    demo_cats = client.get("/api/cats", headers=_headers(demo_token))
    assert demo_cats.status_code == 200
    assert len(demo_cats.json()) >= 3


def test_cross_user_isolation_cats_devices_settings_and_rules(client, created_users):
    token_a, _, _ = _register(client, "alice", created_users)
    token_b, _, _ = _register(client, "bob", created_users)
    headers_a = _headers(token_a)
    headers_b = _headers(token_b)

    cat = client.post(
        "/api/cats",
        json={"name": "A的猫", "breed": "橘猫", "age": 2, "weight_kg": 4.0},
        headers=headers_a,
    )
    assert cat.status_code == 201
    cat_id = cat.json()["id"]
    assert [item["id"] for item in client.get("/api/cats", headers=headers_b).json()] == []
    assert client.get(f"/api/cats/{cat_id}", headers=headers_b).status_code == 404
    assert client.patch(f"/api/cats/{cat_id}", json={"name": "改名"}, headers=headers_b).status_code == 404
    assert client.delete(f"/api/cats/{cat_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/cats/{cat_id}", headers=headers_a).json()["name"] == "A的猫"

    settings_a = client.patch("/api/settings", json={"temp_max_c": 25.0}, headers=headers_a)
    assert settings_a.status_code == 200
    assert settings_a.json()["temp_max_c"] == 25.0
    settings_b = client.get("/api/settings", headers=headers_b)
    assert settings_b.status_code == 200
    assert settings_b.json()["temp_max_c"] == 30.0

    device_id = f"device-a-{uuid.uuid4().hex[:8]}"
    device = client.post(
        "/api/devices",
        json={
            "id": device_id,
            "name": "A的插座",
            "device_type": "smart_plug",
            "state": {"power": "off"},
            "authorized": True,
        },
        headers=headers_a,
    )
    assert device.status_code == 201
    assert [item["id"] for item in client.get("/api/devices", headers=headers_b).json()] == []
    assert client.get(f"/api/devices/{device_id}", headers=headers_b).status_code == 404
    assert client.patch(f"/api/devices/{device_id}", json={"name": "改"}, headers=headers_b).status_code == 404
    assert (
        client.patch(
            f"/api/devices/{device_id}/authorization",
            json={"authorized": False},
            headers=headers_b,
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/devices/{device_id}/limits",
            json={"daily_operation_limit": 1},
            headers=headers_b,
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/devices/{device_id}/commands",
            json={"command": "turn_on", "params": {}},
            headers=headers_b,
        ).status_code
        == 404
    )
    assert client.delete(f"/api/devices/{device_id}", headers=headers_b).status_code == 404

    rule = client.post(
        "/api/auto-rules",
        json={
            "device_id": device_id,
            "description": "A的规则",
            "condition": {"metric": "temp_c", "operator": ">=", "value": 30, "action": "turn_on"},
            "enabled": False,
        },
        headers=headers_a,
    )
    assert rule.status_code == 201
    rule_id = rule.json()["id"]
    assert client.get("/api/auto-rules", headers=headers_b).json() == []
    assert client.get(f"/api/auto-rules/{rule_id}", headers=headers_b).status_code == 404
    assert client.patch(f"/api/auto-rules/{rule_id}", json={"enabled": True}, headers=headers_b).status_code == 404
    assert client.delete(f"/api/auto-rules/{rule_id}", headers=headers_b).status_code == 404


def test_cross_user_events_alerts_activity_recordings_and_files(client, tmp_path, monkeypatch, created_users):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    token_a, user_a, _ = _register(client, "alice", created_users)
    token_b, _, _ = _register(client, "bob", created_users)
    headers_a = _headers(token_a)
    headers_b = _headers(token_b)
    camera_id = f"cam-a-{uuid.uuid4().hex[:8]}"
    event_id = f"evt-a-{uuid.uuid4().hex[:8]}"
    now = int(time.time() * 1000)
    clip_file = tmp_path / "clips" / f"{event_id}.mp4"
    clip_file.parent.mkdir(parents=True)
    clip_file.write_bytes(b"clip-data")
    rec_file = tmp_path / "recordings" / camera_id / "2026-12-24" / f"{camera_id}_120000.mp4"
    rec_file.parent.mkdir(parents=True)
    rec_file.write_bytes(b"recording-data")

    with SessionLocal() as db:
        db.add(
            Camera(
                id=camera_id,
                owner_id=user_a,
                name="A的摄像头",
                location="客厅",
                rtsp_url=None,
                hls_url=None,
                status="online",
                created_ts_ms=now,
            )
        )
        db.add(
            Event(
                id=event_id,
                owner_id=user_a,
                camera_id=camera_id,
                event_type="suspected_eating",
                category="eating",
                cat_id=None,
                identity="uncertain",
                confidence=0.8,
                start_ts_ms=now - 1000,
                end_ts_ms=now,
                weight_change_g=-10.0,
                clip_path=f"storage/clips/{event_id}.mp4",
                meta={},
                created_ts_ms=now,
            )
        )
        db.add(
            ActivityRecord(
                owner_id=user_a,
                camera_id=camera_id,
                zone="food",
                cat_id=None,
                identity="uncertain",
                track_id="1",
                enter_ts_ms=now - 2000,
                leave_ts_ms=now - 1000,
                duration_s=1.0,
                created_ts_ms=now,
            )
        )
        alert = Alert(
            owner_id=user_a,
            event_id=event_id,
            level="warning",
            title="测试告警",
            message="测试告警消息",
            created_ts_ms=now,
            read=False,
        )
        db.add(alert)
        recording = Recording(
            owner_id=user_a,
            camera_id=camera_id,
            file_path=f"storage/recordings/{camera_id}/2026-12-24/{camera_id}_120000.mp4",
            start_ts_ms=now - 120_000,
            end_ts_ms=now,
            size_mb=0.1,
            status="ready",
        )
        db.add(recording)
        db.commit()
        alert_id = alert.id
        recording_id = recording.id

    assert [item["id"] for item in client.get("/api/events", headers=headers_a).json()] == [event_id]
    assert client.get("/api/events", headers=headers_b).json() == []
    assert client.get(f"/api/events/{event_id}", headers=headers_b).status_code == 404
    assert client.get(f"/api/events/{event_id}/clip", headers=headers_b).status_code == 404
    assert client.get(f"/api/events/{event_id}/clip/file", headers=headers_b).status_code == 404
    assert client.get(f"/api/events/{event_id}/clip/file", headers=headers_a).status_code == 200

    activity_a = client.get("/api/activity/records", headers=headers_a)
    assert activity_a.status_code == 200
    assert len(activity_a.json()) == 1
    assert client.get("/api/activity/records", headers=headers_b).json() == []

    alerts_a = client.get("/api/alerts", headers=headers_a)
    assert alerts_a.status_code == 200
    assert [item["id"] for item in alerts_a.json()] == [alert_id]
    assert client.get("/api/alerts", headers=headers_b).json() == []
    assert client.post(f"/api/alerts/{alert_id}/read", headers=headers_b).status_code == 404
    assert client.post(f"/api/alerts/{alert_id}/read", headers=headers_a).status_code == 200

    recordings_a = client.get("/api/recordings", headers=headers_a)
    assert recordings_a.status_code == 200
    assert [item["id"] for item in recordings_a.json()] == [recording_id]
    assert client.get("/api/recordings", headers=headers_b).json() == []
    assert client.get(f"/api/recordings/{recording_id}/file", headers=headers_b).status_code == 404
    file_via_query = client.get(f"/api/recordings/{recording_id}/file", params={"token": token_a})
    assert file_via_query.status_code == 200
    assert file_via_query.content == b"recording-data"


def test_websocket_requires_valid_token(client, created_users):
    token, _, _ = _register(client, "ws", created_users)
    with client.websocket_connect(f"/ws/events?token={token}") as websocket:
        websocket.send_text("ping")
        assert websocket.receive_json()["type"] == "pong"

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/events") as websocket:
            websocket.receive_json()


class _FakeWebSocket:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    async def accept(self) -> None:
        return None

    async def send_json(self, message: dict) -> None:
        self.messages.append(message)


def test_connection_manager_filters_by_user():
    import asyncio

    from app.ws_manager import ConnectionManager

    async def scenario() -> None:
        manager = ConnectionManager()
        ws_a = _FakeWebSocket()
        ws_b = _FakeWebSocket()
        await manager.connect(ws_a, 1)
        await manager.connect(ws_b, 2)
        await manager.broadcast({"type": "alert"}, user_id=1)
        assert len(ws_a.messages) == 1
        assert ws_b.messages == []
        manager.disconnect(ws_a)

    asyncio.run(scenario())
