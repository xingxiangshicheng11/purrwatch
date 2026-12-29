import time
import uuid

import pytest
from sqlalchemy import func

from app import mqtt_client
from app.config import settings
from app.database import SessionLocal, init_db
from app.models import Alert, ControlCommand, Device, SensorNode
from app.services import device_manager, ingest
from app.services.monitor import check_offline_devices, check_offline_sensor_nodes
from tests.helpers import demo_user_id


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(autouse=True)
def preserve_offline_state():
    with SessionLocal() as db:
        node_states = [
            (node.node_id, node.online, node.last_seen_ts_ms, node.updated_ts_ms) for node in db.query(SensorNode).all()
        ]
        device_states = [(device.id, device.online, device.last_seen_ts_ms) for device in db.query(Device).all()]
        max_alert_id = db.query(func.max(Alert.id)).scalar() or 0
    yield
    with SessionLocal() as db:
        for node_id, online, last_seen, updated in node_states:
            node = db.get(SensorNode, node_id)
            if node is not None:
                node.online = online
                node.last_seen_ts_ms = last_seen
                node.updated_ts_ms = updated
        for device_id, online, last_seen in device_states:
            device = db.get(Device, device_id)
            if device is not None:
                device.online = online
                device.last_seen_ts_ms = last_seen
        db.query(Alert).filter(Alert.id > max_alert_id).delete(synchronize_session=False)
        db.commit()


@pytest.fixture
def temp_node():
    node_id = f"test-node-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        db.add(
            SensorNode(
                node_id=node_id,
                owner_id=owner_id,
                online=True,
                last_seen_ts_ms=0,
                sampling_mode="normal",
                updated_ts_ms=now,
            )
        )
        db.commit()
    yield node_id
    with SessionLocal() as db:
        node = db.get(SensorNode, node_id)
        if node is not None:
            db.delete(node)
            db.commit()


@pytest.fixture
def temp_device():
    device_id = f"test-device-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        db.add(
            Device(
                id=device_id,
                owner_id=owner_id,
                name="测试设备",
                device_type="fan",
                online=True,
                state={"power": "off"},
                last_seen_ts_ms=now,
                created_ts_ms=now,
            )
        )
        db.commit()
    yield device_id
    with SessionLocal() as db:
        db.query(ControlCommand).filter(ControlCommand.device_id == device_id).delete(synchronize_session=False)
        device = db.get(Device, device_id)
        if device is not None:
            db.delete(device)
        db.commit()


def test_sensor_status_and_offline_timeout(temp_node):
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        node = ingest.ingest_sensor_status(db, {"node_id": temp_node, "ts_ms": now, "online": True})
        assert node is not None
        assert node.online is True
        assert node.last_seen_ts_ms == now

        alerts = check_offline_sensor_nodes(db, now + 31_000, threshold_s=30)
        assert any(alert.title == "传感器离线" and temp_node in (alert.message or "") for alert in alerts)
        stored = db.get(SensorNode, temp_node)
        assert stored is not None and stored.online is False

        second = check_offline_sensor_nodes(db, now + 62_000, threshold_s=30)
        assert not any(temp_node in (alert.message or "") for alert in second)

        recovered = ingest.ingest_sensor_status(db, {"node_id": temp_node, "ts_ms": now + 63_000, "online": True})
        assert recovered is not None and recovered.online is True

        ingest.ingest_sensor_status(db, {"node_id": temp_node, "ts_ms": now + 64_000, "online": False})
        stored = db.get(SensorNode, temp_node)
        assert stored is not None and stored.online is False
        count = db.query(Alert).filter(Alert.title == "传感器离线", Alert.message.like(f"%{temp_node}%")).count()
        assert count >= 2

        node = db.get(SensorNode, temp_node)
        if node is not None:
            db.delete(node)
            db.commit()


def test_device_state_and_offline_timeout(temp_device):
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        device = ingest.ingest_device_state(
            db,
            {"device_id": temp_device, "ts_ms": now, "online": True, "state": {"power": "on"}},
        )
        assert device is not None
        assert device.last_seen_ts_ms == now
        assert device.state["power"] == "on"

        alerts = check_offline_devices(db, now + 31_000, threshold_s=30)
        assert any(alert.title == "智能设备离线" and temp_device in (alert.message or "") for alert in alerts)
        stored = db.get(Device, temp_device)
        assert stored is not None and stored.online is False

        second = check_offline_devices(db, now + 62_000, threshold_s=30)
        assert not any(temp_device in (alert.message or "") for alert in second)

        ingest.ingest_device_state(
            db,
            {"device_id": temp_device, "ts_ms": now + 63_000, "online": True, "state": {"power": "on"}},
        )
        stored = db.get(Device, temp_device)
        assert stored is not None and stored.online is True

        ingest.ingest_device_state(
            db,
            {"device_id": temp_device, "ts_ms": now + 64_000, "online": False, "state": {"power": "on"}},
        )
        stored = db.get(Device, temp_device)
        assert stored is not None and stored.online is False
        count = db.query(Alert).filter(Alert.title == "智能设备离线", Alert.message.like(f"%{temp_device}%")).count()
        assert count >= 2


def test_device_command_publish_pending_and_ack(temp_device, monkeypatch):
    now = int(time.time() * 1000)
    published: list[tuple[str, dict]] = []

    def fake_publish(topic: str, payload: dict) -> bool:
        published.append((topic, payload))
        return True

    monkeypatch.setattr(settings, "mqtt_enabled", True)
    monkeypatch.setattr(mqtt_client, "publish_message", fake_publish)

    with SessionLocal() as db:
        device = db.get(Device, temp_device)
        assert device is not None
        record, ok, reason = device_manager.execute_command(
            db, device, "turn_on", {"target_temp_c": 26}, source="manual", now_ms=now
        )
        assert ok is True
        assert reason == "ok"
        assert record.status == "pending"
        assert record.acked_ts_ms is None
        assert len(published) == 1
        topic, payload = published[0]
        assert topic == f"pet/device/{temp_device}/command"
        assert payload["command_id"] == record.command_id
        assert payload["command"] == "turn_on"
        assert payload["params"] == {"target_temp_c": 26}
        assert payload["ts_ms"] == now
        db.refresh(device)
        assert device.state == {"power": "off"}

        acked = ingest.ingest_device_ack(
            db,
            {"command_id": record.command_id, "status": "success", "message": "ok", "ts_ms": now + 500},
        )
        assert acked is not None
        assert acked.status == "success"
        assert acked.acked_ts_ms == now + 500

        second_record, ok2, _ = device_manager.execute_command(
            db, device, "turn_off", {}, source="manual", now_ms=now + 1000
        )
        assert ok2 is True
        assert second_record.status == "pending"

        failed = ingest.ingest_device_ack(
            db,
            {
                "command_id": second_record.command_id,
                "status": "failed",
                "message": "device error",
                "ts_ms": now + 1500,
            },
        )
        assert failed is not None
        assert failed.status == "failed"
        assert (
            db.query(Alert).filter(Alert.title == "智能设备控制失败", Alert.message.like(f"%{temp_device}%")).count()
            == 1
        )

        ingest.ingest_device_ack(
            db,
            {
                "command_id": second_record.command_id,
                "status": "failed",
                "message": "device error",
                "ts_ms": now + 1600,
            },
        )
        assert (
            db.query(Alert).filter(Alert.title == "智能设备控制失败", Alert.message.like(f"%{temp_device}%")).count()
            == 1
        )


def test_feeder_feed_ack_publishes_food_weight_delta(temp_device, monkeypatch):
    now = int(time.time() * 1000)
    published: list[tuple[str, dict]] = []

    def fake_publish(topic: str, payload: dict) -> bool:
        published.append((topic, payload))
        return True

    monkeypatch.setattr(settings, "mqtt_enabled", True)
    monkeypatch.setattr(mqtt_client, "publish_message", fake_publish)

    with SessionLocal() as db:
        device = db.get(Device, temp_device)
        assert device is not None
        device.device_type = "pet_feeder"
        device.state = {"power": "on", "last_feed_portions": 0}
        db.commit()

        record, ok, reason = device_manager.execute_command(
            db, device, "feed", {"portions": 1}, source="manual", now_ms=now
        )
        assert ok is True and reason == "ok"
        assert published[-1][0] == f"pet/device/{temp_device}/command"

        acked = ingest.ingest_device_ack(
            db,
            {"command_id": record.command_id, "status": "success", "message": "ok", "ts_ms": now + 500},
        )
        assert acked is not None and acked.status == "success"
        weight_topic = f"pet/sensor/{settings.sensor_node_id}/cmd/weight"
        weight_pubs = [item for item in published if item[0] == weight_topic]
        assert weight_pubs == [(weight_topic, {"ts_ms": now + 500, "delta_food_g": 15.0})]

        ingest.ingest_device_ack(
            db,
            {"command_id": record.command_id, "status": "success", "message": "ok", "ts_ms": now + 600},
        )
        assert len([item for item in published if item[0] == weight_topic]) == 1

        failed_record, ok2, _ = device_manager.execute_command(
            db, device, "feed", {"portions": 1}, source="manual", now_ms=now + 1000
        )
        assert ok2 is True
        ingest.ingest_device_ack(
            db,
            {"command_id": failed_record.command_id, "status": "failed", "message": "jam", "ts_ms": now + 1500},
        )
        assert len([item for item in published if item[0] == weight_topic]) == 1


def test_device_command_publish_failure_records_failed_and_alert(temp_device, monkeypatch):
    now = int(time.time() * 1000)
    monkeypatch.setattr(settings, "mqtt_enabled", True)
    monkeypatch.setattr(mqtt_client, "publish_message", lambda topic, payload: False)

    with SessionLocal() as db:
        device = db.get(Device, temp_device)
        assert device is not None
        record, ok, reason = device_manager.execute_command(db, device, "turn_on", now_ms=now)
        assert ok is False
        assert reason == "mqtt publish failed"
        assert record.status == "failed"
        assert record.acked_ts_ms == now
        alert = db.query(Alert).filter(Alert.title == "智能设备控制失败", Alert.message.like(f"%{temp_device}%")).one()
        assert "mqtt publish failed" in (alert.message or "")


def test_device_command_demo_fallback_when_mqtt_disabled(temp_device, monkeypatch):
    now = int(time.time() * 1000)
    monkeypatch.setattr(settings, "mqtt_enabled", False)

    with SessionLocal() as db:
        device = db.get(Device, temp_device)
        assert device is not None
        record, ok, reason = device_manager.execute_command(db, device, "turn_on", now_ms=now)
        assert ok is True
        assert reason == "ok"
        assert record.status == "success"
        assert record.acked_ts_ms == now + 180
        db.refresh(device)
        assert device.state["power"] == "on"


def test_mqtt_dispatch_handles_sensor_status(temp_node):
    now = int(time.time() * 1000)
    mqtt_client._dispatch(f"pet/sensor/{temp_node}/status", {"node_id": temp_node, "ts_ms": now, "online": True})
    with SessionLocal() as db:
        node = db.get(SensorNode, temp_node)
        assert node is not None
        assert node.online is True
        assert node.last_seen_ts_ms == now
        db.delete(node)
        db.commit()
