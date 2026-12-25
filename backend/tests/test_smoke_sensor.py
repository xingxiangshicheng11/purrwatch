import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func

from app.database import SessionLocal, init_db
from app.main import app
from app.models import Alert, Camera, Event, SensorNode, SensorReading, User
from app.services import ingest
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
def smoke_env():
    camera_id = f"test-smoke-cam-{uuid.uuid4().hex[:8]}"
    node_id = f"smoke-{uuid.uuid4().hex[:8]}"
    username = f"smoke-owner-{uuid.uuid4().hex[:8]}"
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        user = User(username=username, password_hash="test", role="user", created_ts_ms=now)
        db.add(user)
        db.flush()
        owner_id = user.id
        db.add(
            Camera(
                id=camera_id,
                owner_id=owner_id,
                name="烟感测试摄像头",
                location="客厅",
                rtsp_url=None,
                hls_url=None,
                status="online",
                created_ts_ms=now,
            )
        )
        db.add(
            SensorNode(
                node_id=node_id,
                owner_id=owner_id,
                name="烟感测试节点",
                location="客厅",
                online=True,
                last_seen_ts_ms=now,
                sampling_mode="normal",
                updated_ts_ms=now,
            )
        )
        db.commit()
    yield camera_id, node_id, owner_id
    with SessionLocal() as db:
        db.query(Event).filter(Event.camera_id == camera_id).delete(synchronize_session=False)
        db.query(Alert).filter(Alert.message.like(f"%{node_id}%")).delete(synchronize_session=False)
        db.query(SensorReading).filter(SensorReading.node_id == node_id).delete(synchronize_session=False)
        node = db.get(SensorNode, node_id)
        if node is not None:
            db.delete(node)
        camera = db.get(Camera, camera_id)
        if camera is not None:
            db.delete(camera)
        user = db.get(User, owner_id)
        if user is not None:
            db.delete(user)
        db.commit()


def test_smoke_voltage_threshold_creates_critical_alert_and_event(smoke_env, client):
    camera_id, node_id, _ = smoke_env
    base = 1_700_400_000_000 + (uuid.uuid4().int % 100_000_000)
    with SessionLocal() as db:
        reading = ingest.ingest_telemetry(db, {"node_id": node_id, "ts_ms": base, "smoke_mv": 1800.0})
        assert reading is not None
        assert reading.smoke_mv == 1800.0
        assert reading.smoke_alarm is None

        event = db.query(Event).filter(Event.camera_id == camera_id, Event.event_type == "anomaly_smoke").one()
        assert event.category == "anomaly"
        assert event.cat_id is None
        assert event.identity == "uncertain"
        assert event.start_ts_ms == base
        assert event.end_ts_ms == base
        assert event.meta["source"] == "smoke_sensor"
        assert event.meta["node_id"] == node_id
        assert event.meta["smoke_mv"] == 1800.0
        assert event.meta["smoke_alarm"] is None
        assert event.meta["threshold_mv"] == 1500.0

        alert = db.query(Alert).filter(Alert.event_id == event.id).one()
        assert alert.title == "烟雾异常"
        assert alert.level == "critical"
        assert node_id in (alert.message or "")
        assert "1800.0" in (alert.message or "")

    settings = client.get("/api/settings")
    assert settings.status_code == 200
    assert settings.json()["smoke_mv_threshold"] == 1500.0


def test_smoke_alarm_flag_triggers_once_and_dedupes(smoke_env):
    camera_id, node_id, _ = smoke_env
    base = 1_700_500_000_000 + (uuid.uuid4().int % 100_000_000)
    with SessionLocal() as db:
        first = ingest.ingest_telemetry(
            db,
            {"node_id": node_id, "ts_ms": base, "smoke_alarm": True, "smoke_mv": 86.0},
        )
        assert first is not None
        assert first.smoke_alarm is True
        assert db.query(Event).filter(Event.camera_id == camera_id).count() == 1
        assert db.query(Alert).filter(Alert.owner_id == first.owner_id, Alert.title == "烟雾异常").count() == 1

        repeated = ingest.ingest_telemetry(
            db,
            {"node_id": node_id, "ts_ms": base + 1000, "smoke_alarm": True, "smoke_mv": 90.0},
        )
        assert repeated is not None
        assert db.query(Event).filter(Event.camera_id == camera_id).count() == 1
        assert db.query(Alert).filter(Alert.owner_id == first.owner_id, Alert.title == "烟雾异常").count() == 1

        duplicate = ingest.ingest_telemetry(
            db,
            {"node_id": node_id, "ts_ms": base, "smoke_alarm": True, "smoke_mv": 86.0},
        )
        assert duplicate is not None
        assert duplicate.id == first.id
        assert db.query(Event).filter(Event.camera_id == camera_id).count() == 1
        assert db.query(Alert).filter(Alert.owner_id == first.owner_id, Alert.title == "烟雾异常").count() == 1

        later = ingest.ingest_telemetry(
            db,
            {"node_id": node_id, "ts_ms": base + 61_000, "smoke_alarm": True, "smoke_mv": 91.0},
        )
        assert later is not None
        assert db.query(Event).filter(Event.camera_id == camera_id).count() == 2
        assert db.query(Alert).filter(Alert.owner_id == first.owner_id, Alert.title == "烟雾异常").count() == 2


def test_latest_telemetry_api_returns_smoke_fields(client):
    node_id = f"smoke-api-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000)
    base = 1_700_550_000_000 + (uuid.uuid4().int % 100_000_000)
    try:
        with SessionLocal() as db:
            db.add(
                SensorNode(
                    node_id=node_id,
                    owner_id=owner_id,
                    name="烟感接口测试节点",
                    location="客厅",
                    online=True,
                    last_seen_ts_ms=now,
                    sampling_mode="normal",
                    updated_ts_ms=now,
                )
            )
            db.commit()
            reading = ingest.ingest_telemetry(
                db, {"node_id": node_id, "ts_ms": base, "smoke_mv": 86.0, "smoke_alarm": False}
            )
            assert reading is not None
        response = client.get("/api/telemetry/latest", params={"node_id": node_id})
        assert response.status_code == 200
        body = response.json()
        assert body["smoke_mv"] == 86.0
        assert body["smoke_alarm"] is False
    finally:
        with SessionLocal() as db:
            db.query(SensorReading).filter(SensorReading.node_id == node_id).delete(synchronize_session=False)
            node = db.get(SensorNode, node_id)
            if node is not None:
                db.delete(node)
            db.commit()


def test_smoke_alarm_without_camera_creates_alert_only():
    username = f"smoke-user-{uuid.uuid4().hex[:8]}"
    node_id = f"smoke-{uuid.uuid4().hex[:8]}"
    now = int(time.time() * 1000)
    base = 1_700_600_000_000 + (uuid.uuid4().int % 100_000_000)
    owner_id = None
    try:
        with SessionLocal() as db:
            user = User(username=username, password_hash="test", role="user", created_ts_ms=now)
            db.add(user)
            db.flush()
            owner_id = user.id
            db.add(
                SensorNode(
                    node_id=node_id,
                    owner_id=owner_id,
                    name="无摄像头烟感",
                    location="客厅",
                    online=True,
                    last_seen_ts_ms=now,
                    sampling_mode="normal",
                    updated_ts_ms=now,
                )
            )
            db.commit()
            reading = ingest.ingest_telemetry(db, {"node_id": node_id, "ts_ms": base, "smoke_alarm": True})
            assert reading is not None
            assert db.query(Event).filter(Event.owner_id == owner_id).count() == 0
            alerts = db.query(Alert).filter(Alert.owner_id == owner_id, Alert.title == "烟雾异常").all()
            assert len(alerts) == 1
            assert alerts[0].level == "critical"
            assert alerts[0].event_id is None
    finally:
        with SessionLocal() as db:
            db.query(Alert).filter(Alert.message.like(f"%{node_id}%")).delete(synchronize_session=False)
            db.query(SensorReading).filter(SensorReading.node_id == node_id).delete(synchronize_session=False)
            node = db.get(SensorNode, node_id)
            if node is not None:
                db.delete(node)
            if owner_id is not None:
                user = db.get(User, owner_id)
                if user is not None:
                    db.delete(user)
            db.commit()
