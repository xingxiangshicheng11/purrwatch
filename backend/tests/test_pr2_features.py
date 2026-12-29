import time
import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func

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
from app.services import ingest, monitor
from app.services.rule_engine import evaluate_condition, execute_auto_rules
from app.services.time_utils import BEIJING_TZ, within_beijing_time_range
from tests.helpers import authenticate_demo, demo_user_id


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


@pytest.fixture(autouse=True)
def alert_guard():
    with SessionLocal() as db:
        max_alert_id = db.query(func.max(Alert.id)).scalar() or 0
    yield
    with SessionLocal() as db:
        db.query(Alert).filter(Alert.id > max_alert_id).delete(synchronize_session=False)
        db.commit()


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
    return body["access_token"], body["user"]["id"]


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_device_room_brand_model_and_filter(client):
    room = f"房间-{uuid.uuid4().hex[:6]}"
    device_ids: list[str] = []
    try:
        for name, model in (("净化器", "AP-1"), ("加湿器", "HM-1")):
            device_id = f"test-fields-{uuid.uuid4().hex[:8]}"
            device_ids.append(device_id)
            response = client.post(
                "/api/devices",
                json={
                    "id": device_id,
                    "name": name,
                    "device_type": "air_purifier" if name == "净化器" else "humidifier",
                    "room": room,
                    "brand": "DemoBrand",
                    "model": model,
                    "state": {"power": "off"},
                },
            )
            assert response.status_code == 201
            body = response.json()
            assert body["room"] == room
            assert body["brand"] == "DemoBrand"
            assert body["model"] == model

        filtered = client.get("/api/devices", params={"room": room})
        assert filtered.status_code == 200
        assert {item["id"] for item in filtered.json()} == set(device_ids)

        patched = client.patch(
            f"/api/devices/{device_ids[0]}",
            json={"room": f"{room}-新", "brand": "NewBrand", "model": "AP-2"},
        )
        assert patched.status_code == 200
        assert patched.json()["room"] == f"{room}-新"
        assert patched.json()["brand"] == "NewBrand"
        assert client.get("/api/devices", params={"room": room}).json()[0]["id"] == device_ids[1]
    finally:
        for device_id in device_ids:
            client.delete(f"/api/devices/{device_id}")


def test_camera_config_heartbeat_offline_and_isolation(client, created_users):
    token_a, _ = _register(client, "cam-a", created_users)
    token_b, _ = _register(client, "cam-b", created_users)
    headers_a = _headers(token_a)
    headers_b = _headers(token_b)
    camera_id = f"test-cam-cfg-{uuid.uuid4().hex[:8]}"
    created = client.post(
        "/api/cameras",
        json={
            "id": camera_id,
            "name": "测试摄像头",
            "location": "客厅",
            "rtsp_url": "rtsp://127.0.0.1/test",
            "hls_url": "http://127.0.0.1:8888/test/index.m3u8",
        },
        headers=headers_a,
    )
    assert created.status_code == 201
    assert created.json()["status"] == "offline"
    assert created.json()["last_seen_ts_ms"] is None

    duplicate = client.post(
        "/api/cameras",
        json={"id": camera_id, "name": "重复", "location": "客厅"},
        headers=headers_a,
    )
    assert duplicate.status_code == 409
    second = client.post(
        "/api/cameras",
        json={"id": f"test-cam-extra-{uuid.uuid4().hex[:8]}", "name": "第二路摄像头"},
        headers=headers_a,
    )
    assert second.status_code == 201
    assert len(client.get("/api/cameras", headers=headers_a).json()) == 2
    assert client.get("/api/cameras", headers=headers_b).json() == []
    assert client.get(f"/api/cameras/{camera_id}", headers=headers_b).status_code == 404
    assert client.patch(f"/api/cameras/{camera_id}", json={"name": "改"}, headers=headers_b).status_code == 404
    assert (
        client.post(
            f"/api/cameras/{camera_id}/heartbeat",
            json={"online": True},
            headers=headers_b,
        ).status_code
        == 404
    )

    patched = client.patch(
        f"/api/cameras/{camera_id}",
        json={"name": "测试摄像头-更新", "location": "卧室"},
        headers=headers_a,
    )
    assert patched.status_code == 200
    assert patched.json()["location"] == "卧室"

    heartbeat = client.post(
        f"/api/cameras/{camera_id}/heartbeat",
        json={"online": True},
        headers=headers_a,
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json()["status"] == "online"
    assert heartbeat.json()["last_seen_ts_ms"] is not None

    owner_a = created_users[-2]
    with SessionLocal() as db:
        alerts = monitor.check_offline_cameras(db, int(time.time() * 1000) + 31_000, 30, owner_id=owner_a)
        assert any(alert.title == "摄像头离线" and camera_id in (alert.message or "") for alert in alerts)
        stored = db.get(Camera, camera_id)
        assert stored is not None and stored.status == "offline"
        second = monitor.check_offline_cameras(db, int(time.time() * 1000) + 62_000, 30, owner_id=owner_a)
        assert not any(camera_id in (alert.message or "") for alert in second)

    recovered = client.post(
        f"/api/cameras/{camera_id}/heartbeat",
        json={"online": True},
        headers=headers_a,
    )
    assert recovered.status_code == 200
    assert recovered.json()["status"] == "online"


def test_sensor_node_config_and_isolation(client, created_users):
    token_a, _ = _register(client, "node-a", created_users)
    token_b, _ = _register(client, "node-b", created_users)
    headers_a = _headers(token_a)
    headers_b = _headers(token_b)
    node_id = f"test-node-cfg-{uuid.uuid4().hex[:8]}"
    created = client.post(
        "/api/sensor-nodes",
        json={"node_id": node_id, "name": "称重节点", "location": "餐厅"},
        headers=headers_a,
    )
    assert created.status_code == 201
    assert created.json()["node_id"] == node_id
    assert created.json()["name"] == "称重节点"
    assert created.json()["online"] is False

    duplicate = client.post(
        "/api/sensor-nodes",
        json={"node_id": node_id, "name": "重复"},
        headers=headers_a,
    )
    assert duplicate.status_code == 409
    assert client.get("/api/sensor-nodes", headers=headers_b).json() == []
    assert client.get(f"/api/sensor-nodes/{node_id}", headers=headers_b).status_code == 404
    assert (
        client.patch(
            f"/api/sensor-nodes/{node_id}",
            json={"name": "改"},
            headers=headers_b,
        ).status_code
        == 404
    )

    patched = client.patch(
        f"/api/sensor-nodes/{node_id}",
        json={"name": "称重节点-更新", "location": "客厅"},
        headers=headers_a,
    )
    assert patched.status_code == 200
    assert patched.json()["name"] == "称重节点-更新"
    assert patched.json()["location"] == "客厅"


def test_manual_override_disables_auto_and_creates_reminder_once(client):
    device_id = f"test-override-{uuid.uuid4().hex[:8]}"
    try:
        created = client.post(
            "/api/devices",
            json={
                "id": device_id,
                "name": "手动优先插座",
                "device_type": "smart_plug",
                "authorized": True,
                "state": {"power": "off"},
            },
        )
        assert created.status_code == 201
        assert created.json()["authorized"] is True
        rule = client.post(
            "/api/auto-rules",
            json={
                "device_id": device_id,
                "description": "湿度高自动开插座",
                "condition": {
                    "metric": "humidity",
                    "operator": ">=",
                    "value": 60,
                    "action": "turn_on",
                },
                "enabled": True,
            },
        )
        assert rule.status_code == 201

        command = client.post(
            f"/api/devices/{device_id}/commands",
            json={"command": "turn_off", "params": {}},
        )
        assert command.status_code == 201
        device_after = client.get(f"/api/devices/{device_id}").json()
        assert device_after["authorized"] is False
        with SessionLocal() as db:
            stored = db.get(Device, device_id)
            assert stored is not None and stored.manual_override_ts_ms is not None
            now = int(time.time() * 1000)
            own_before = db.query(ControlCommand).filter(ControlCommand.device_id == device_id).count()
            execute_auto_rules(db, {"humidity": 70}, now_ms=now, owner_id=demo_user_id())
            assert db.query(ControlCommand).filter(ControlCommand.device_id == device_id).count() == own_before
            reminder_count = (
                db.query(Alert)
                .filter(
                    Alert.title == "自动控制已暂停，请重新授权",
                    Alert.message.like(f"%{device_id}%"),
                )
                .count()
            )
            assert reminder_count == 1
            execute_auto_rules(db, {"humidity": 70}, now_ms=now + 1000, owner_id=demo_user_id())
            assert (
                db.query(Alert)
                .filter(
                    Alert.title == "自动控制已暂停，请重新授权",
                    Alert.message.like(f"%{device_id}%"),
                )
                .count()
                == 1
            )

        reauthorized = client.patch(
            f"/api/devices/{device_id}/authorization",
            json={"authorized": True},
        )
        assert reauthorized.status_code == 200
        assert reauthorized.json()["authorized"] is True
        with SessionLocal() as db:
            stored = db.get(Device, device_id)
            assert stored is not None and stored.manual_override_ts_ms is None
            now = int(time.time() * 1000)
            before = db.query(ControlCommand).filter(ControlCommand.device_id == device_id).count()
            execute_auto_rules(db, {"humidity": 70}, now_ms=now + 61_000, owner_id=demo_user_id())
            assert db.query(ControlCommand).filter(ControlCommand.device_id == device_id).count() == before + 1
    finally:
        client.delete(f"/api/devices/{device_id}")


def test_auto_rule_time_range_and_new_metrics(client):
    night = int(datetime(2026, 1, 1, 23, 0, tzinfo=BEIJING_TZ).timestamp() * 1000)
    noon = int(datetime(2026, 1, 1, 12, 0, tzinfo=BEIJING_TZ).timestamp() * 1000)
    assert within_beijing_time_range(night, ["22:00", "07:00"]) is True
    assert within_beijing_time_range(noon, ["22:00", "07:00"]) is False
    assert within_beijing_time_range(noon, ["08:00", "18:00"]) is True
    condition = {
        "metric": "illuminance",
        "operator": ">=",
        "value": 500,
        "action": "turn_on",
        "time_range": ["22:00", "07:00"],
    }
    assert evaluate_condition(condition, {"illuminance": 600}, now_ms=night) is True
    assert evaluate_condition(condition, {"illuminance": 600}, now_ms=noon) is False

    node_id = f"test-env-node-{uuid.uuid4().hex[:8]}"
    device_id = f"test-rule-metrics-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    try:
        with SessionLocal() as db:
            db.add(
                SensorNode(
                    node_id=node_id,
                    owner_id=owner_id,
                    name="环境节点",
                    location="客厅",
                    online=True,
                    last_seen_ts_ms=0,
                    sampling_mode="normal",
                    updated_ts_ms=0,
                )
            )
            db.add(
                Device(
                    id=device_id,
                    owner_id=owner_id,
                    name="规则指标设备",
                    device_type="smart_plug",
                    online=True,
                    state={"power": "off"},
                    last_seen_ts_ms=int(time.time() * 1000),
                    created_ts_ms=int(time.time() * 1000),
                )
            )
            db.add(DeviceAuthorization(device_id=device_id, authorized=True, updated_ts_ms=0))
            rule = AutoRule(
                owner_id=owner_id,
                device_id=device_id,
                description="光照高开插座",
                condition={
                    "metric": "illuminance",
                    "operator": ">=",
                    "value": 500,
                    "action": "turn_on",
                },
                enabled=True,
                created_ts_ms=0,
            )
            db.add(rule)
            db.commit()
            now = int(time.time() * 1000)
            reading = ingest.ingest_telemetry(
                db,
                {
                    "node_id": node_id,
                    "ts_ms": now,
                    "food_g": 400.0,
                    "water_g": 1200.0,
                    "temp_c": 24.0,
                    "humidity": 50.0,
                    "illuminance": 650.0,
                    "pir_motion": True,
                },
            )
            assert reading is not None
            assert reading.illuminance == 650.0
            assert reading.pir_motion is True
            stored_reading = (
                db.query(SensorReading)
                .filter(SensorReading.node_id == node_id)
                .order_by(SensorReading.id.desc())
                .first()
            )
            assert stored_reading is not None
            assert stored_reading.illuminance == 650.0
            assert stored_reading.pir_motion is True
            commands = db.query(ControlCommand).filter(ControlCommand.device_id == device_id).all()
            assert len(commands) == 1
    finally:
        with SessionLocal() as db:
            db.query(ControlCommand).filter(ControlCommand.device_id == device_id).delete(synchronize_session=False)
            db.query(AutoRule).filter(AutoRule.device_id == device_id).delete(synchronize_session=False)
            auth = db.get(DeviceAuthorization, device_id)
            if auth is not None:
                db.delete(auth)
            device = db.get(Device, device_id)
            if device is not None:
                db.delete(device)
            db.query(SensorReading).filter(SensorReading.node_id == node_id).delete(synchronize_session=False)
            node = db.get(SensorNode, node_id)
            if node is not None:
                db.delete(node)
            db.commit()

    telemetry = client.get("/api/telemetry/latest")
    assert telemetry.status_code == 200
    assert telemetry.json()["illuminance"] is None or isinstance(telemetry.json()["illuminance"], float)
