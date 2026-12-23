import time
import uuid

import pytest
from sqlalchemy import func

from app import mqtt_client
from app.config import settings
from app.database import SessionLocal, init_db
from app.models import Alert, ControlCommand, Device
from app.services import device_manager, ingest, monitor
from app.services.settings_manager import get_settings, update_settings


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


@pytest.fixture
def temp_device():
    device_id = f"test-timeout-{uuid.uuid4().hex[:8]}"
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        db.add(
            Device(
                id=device_id,
                name="超时测试设备",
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


def test_pending_command_timeout_marks_failed_and_alerts(temp_device, monkeypatch):
    now = int(time.time() * 1000)
    monkeypatch.setattr(settings, "mqtt_enabled", True)
    monkeypatch.setattr(mqtt_client, "publish_message", lambda topic, payload: True)
    with SessionLocal() as db:
        device = db.get(Device, temp_device)
        assert device is not None
        record, ok, reason = device_manager.execute_command(db, device, "turn_on", {}, source="manual", now_ms=now)
        assert ok is True
        assert reason == "ok"
        assert record.status == "pending"

        assert monitor.check_command_ack_timeouts(db, now + 29_000, timeout_s=30) == []
        db.refresh(record)
        assert record.status == "pending"

        alerts = monitor.check_command_ack_timeouts(db, now + 30_000, timeout_s=30)
        assert len(alerts) == 1
        assert alerts[0].title == "智能设备控制失败"
        assert alerts[0].level == "warning"
        assert "超时" in (alerts[0].message or "")

        db.refresh(record)
        assert record.status == "failed"
        assert record.acked_ts_ms == now + 30_000
        assert record.message == "device ack timeout (30s)"

        assert monitor.check_command_ack_timeouts(db, now + 60_000, timeout_s=30) == []
        assert (
            db.query(Alert).filter(Alert.title == "智能设备控制失败", Alert.message.like(f"%{temp_device}%")).count()
            == 1
        )

        late = ingest.ingest_device_ack(
            db,
            {
                "command_id": record.command_id,
                "status": "success",
                "message": "late ack",
                "ts_ms": now + 61_000,
            },
        )
        assert late is not None
        assert late.status == "failed"
        assert late.message == "device ack timeout (30s)"


def test_timeout_checks_use_command_ack_timeout_setting(temp_device):
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        previous = get_settings(db)["command_ack_timeout_s"]
        assert previous >= 1
        try:
            update_settings(db, {"command_ack_timeout_s": 5}, now)
            command = ControlCommand(
                command_id=f"cmd-timeout-{uuid.uuid4().hex[:8]}",
                device_id=temp_device,
                command="turn_on",
                params={},
                status="pending",
                message="command published, waiting for device ack",
                issued_ts_ms=now,
                acked_ts_ms=None,
            )
            db.add(command)
            db.commit()
            db.refresh(command)

            assert monitor.run_command_timeout_checks(db, now + 4_000) == []
            db.refresh(command)
            assert command.status == "pending"

            alerts = monitor.run_command_timeout_checks(db, now + 5_000)
            assert any(temp_device in (alert.message or "") for alert in alerts)
            db.refresh(command)
            assert command.status == "failed"
            assert "5s" in (command.message or "")
        finally:
            update_settings(db, {"command_ack_timeout_s": previous}, now)


def test_timeout_ignores_non_pending_commands(temp_device):
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        command = ControlCommand(
            command_id=f"cmd-success-{uuid.uuid4().hex[:8]}",
            device_id=temp_device,
            command="turn_on",
            params={},
            status="success",
            message="ok",
            issued_ts_ms=now - 60_000,
            acked_ts_ms=now - 59_000,
        )
        db.add(command)
        db.commit()
        db.refresh(command)

        alerts = monitor.check_command_ack_timeouts(db, now, timeout_s=30)
        assert not any(temp_device in (alert.message or "") for alert in alerts)
        db.refresh(command)
        assert command.status == "success"
