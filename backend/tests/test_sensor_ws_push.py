import time
import uuid

import pytest
from sqlalchemy import func

from app.database import SessionLocal, init_db
from app.models import Alert, SensorNode, SensorReading
from app.services import ingest, monitor
from tests.helpers import demo_user_id


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(autouse=True)
def alert_guard():
    with SessionLocal() as db:
        max_alert_id = db.query(func.max(Alert.id)).scalar() or 0
    yield
    with SessionLocal() as db:
        db.query(Alert).filter(Alert.id > max_alert_id).delete(synchronize_session=False)
        db.commit()


def _create_node(node_id: str, online: bool, last_seen_ts_ms: int | None = None) -> int:
    owner_id = demo_user_id()
    with SessionLocal() as db:
        db.add(
            SensorNode(
                node_id=node_id,
                owner_id=owner_id,
                name="WS 推送测试节点",
                location="测试区域",
                online=online,
                last_seen_ts_ms=last_seen_ts_ms,
                sampling_mode="normal",
                updated_ts_ms=int(time.time() * 1000),
            )
        )
        db.commit()
    return owner_id


def _cleanup_node(node_id: str) -> None:
    with SessionLocal() as db:
        db.query(SensorReading).filter(SensorReading.node_id == node_id).delete(synchronize_session=False)
        node = db.get(SensorNode, node_id)
        if node is not None:
            db.delete(node)
        db.commit()


def test_telemetry_broadcasts_telemetry_and_online_state(monkeypatch):
    node_id = f"ws-node-{uuid.uuid4().hex[:8]}"
    owner_id = _create_node(node_id, online=False)
    base = 1_700_700_000_000 + (uuid.uuid4().int % 100_000_000)
    messages: list[tuple[dict, int | None]] = []

    def fake_broadcast(message: dict, user_id: int | None = None) -> None:
        messages.append((message, user_id))

    monkeypatch.setattr(ingest.manager, "broadcast_sync", fake_broadcast)
    try:
        with SessionLocal() as db:
            reading = ingest.ingest_telemetry(
                db,
                {
                    "node_id": node_id,
                    "ts_ms": base,
                    "temp_c": 23.5,
                    "humidity": 50.0,
                    "illuminance": 320.0,
                },
            )
            assert reading is not None
        kinds = [message["type"] for message, _ in messages]
        assert "telemetry" in kinds
        assert "sensor_state" in kinds
        telemetry = next(message for message, _ in messages if message["type"] == "telemetry")
        assert telemetry["data"]["node_id"] == node_id
        assert telemetry["data"]["temp_c"] == 23.5
        assert telemetry["data"]["illuminance"] == 320.0
        state = next(message for message, _ in messages if message["type"] == "sensor_state")
        assert state["data"]["node_id"] == node_id
        assert state["data"]["online"] is True
        assert all(user_id == owner_id for _, user_id in messages)
    finally:
        _cleanup_node(node_id)


def test_sensor_status_broadcasts_online_and_offline(monkeypatch):
    node_id = f"ws-status-{uuid.uuid4().hex[:8]}"
    owner_id = _create_node(node_id, online=True, last_seen_ts_ms=int(time.time() * 1000))
    messages: list[tuple[dict, int | None]] = []

    def fake_broadcast(message: dict, user_id: int | None = None) -> None:
        messages.append((message, user_id))

    monkeypatch.setattr(ingest.manager, "broadcast_sync", fake_broadcast)
    base = int(time.time() * 1000) + 3000
    try:
        with SessionLocal() as db:
            offline = ingest.ingest_sensor_status(db, {"node_id": node_id, "ts_ms": base, "online": False})
            assert offline is not None
            assert offline.online is False
            online = ingest.ingest_sensor_status(db, {"node_id": node_id, "ts_ms": base + 1000, "online": True})
            assert online is not None
            assert online.online is True
        states = [message["data"] for message, _ in messages if message["type"] == "sensor_state"]
        assert [state["online"] for state in states] == [False, True]
        assert all(state["node_id"] == node_id for state in states)
        assert all(user_id == owner_id for _, user_id in messages)
    finally:
        _cleanup_node(node_id)


def test_monitor_offline_broadcasts_sensor_state(monkeypatch):
    node_id = f"ws-monitor-{uuid.uuid4().hex[:8]}"
    now = int(time.time() * 1000)
    _create_node(node_id, online=True, last_seen_ts_ms=now - 60_000)
    messages: list[tuple[dict, int | None]] = []

    def fake_broadcast(message: dict, user_id: int | None = None) -> None:
        messages.append((message, user_id))

    monkeypatch.setattr(monitor.manager, "broadcast_sync", fake_broadcast)
    try:
        with SessionLocal() as db:
            alerts = monitor.check_offline_sensor_nodes(db, now, threshold_s=30)
            assert any(alert.title == "传感器离线" for alert in alerts)
        states = [message["data"] for message, _ in messages if message["type"] == "sensor_state"]
        assert states
        assert states[-1]["node_id"] == node_id
        assert states[-1]["online"] is False
    finally:
        _cleanup_node(node_id)
