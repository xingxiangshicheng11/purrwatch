import time
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func

from app.config import settings
from app.database import SessionLocal, init_db
from app.main import app
from app.models import (
    ActivityRecord,
    Alert,
    AutoRule,
    Camera,
    ControlCommand,
    Device,
    DeviceAuthorization,
    Event,
    SensorNode,
    SensorReading,
)
from app.services import ingest, monitor
from app.services.activity_manager import close_open_activity_records
from app.services.rule_engine import execute_auto_rules
from app.services.tracking import clear_latest_tracking
from tests.helpers import authenticate_demo, demo_user_id

MS_PER_HOUR = 3600 * 1000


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


def _cleanup_camera(camera_id: str) -> None:
    clear_latest_tracking(camera_id)
    with SessionLocal() as db:
        db.query(Event).filter(Event.camera_id == camera_id).delete(synchronize_session=False)
        db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).delete(synchronize_session=False)
        camera = db.get(Camera, camera_id)
        if camera is not None:
            db.delete(camera)
        db.commit()


def test_zone_ignores_all_weight_sources(monkeypatch):
    target_node = f"test-weight-{uuid.uuid4().hex[:6]}"
    other_node = f"test-env-{uuid.uuid4().hex[:6]}"
    camera_id = f"test-zone-cam-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    monkeypatch.setattr(settings, "sensor_node_id", target_node)
    base = 1_700_000_000_000 + (uuid.uuid4().int % 100_000_000)
    t1, t2 = base, base + 30_000
    try:
        with SessionLocal() as db:
            db.add(
                Camera(
                    id=camera_id,
                    owner_id=owner_id,
                    name="测试摄像头",
                    location="测试区域",
                    rtsp_url=None,
                    hls_url=None,
                    status="online",
                    created_ts_ms=int(time.time() * 1000),
                )
            )
            db.add_all(
                [
                    SensorReading(
                        owner_id=owner_id,
                        node_id=target_node,
                        ts_ms=t1,
                        food_g=400.0,
                        water_g=1200.0,
                        temp_c=24.0,
                        humidity=50.0,
                        sampling_mode="normal",
                    ),
                    SensorReading(
                        owner_id=owner_id,
                        node_id=other_node,
                        ts_ms=t1,
                        food_g=400.0,
                        water_g=1200.0,
                        temp_c=24.0,
                        humidity=50.0,
                        sampling_mode="normal",
                    ),
                    SensorReading(
                        owner_id=owner_id,
                        node_id=target_node,
                        ts_ms=t2,
                        food_g=400.0,
                        water_g=1170.0,
                        temp_c=24.0,
                        humidity=50.0,
                        sampling_mode="normal",
                    ),
                    SensorReading(
                        owner_id=owner_id,
                        node_id=other_node,
                        ts_ms=t2,
                        food_g=400.0,
                        water_g=900.0,
                        temp_c=24.0,
                        humidity=50.0,
                        sampling_mode="normal",
                    ),
                ]
            )
            db.commit()
            enter = {
                "camera_id": camera_id,
                "ts_ms": t1,
                "zone": "water",
                "state": "enter",
                "track_id": 21,
                "cat_id": "cat_a",
                "identity": "confirmed",
            }
            ingest.ingest_ai_zone(db, enter)
            event = ingest.ingest_ai_zone(db, {**enter, "ts_ms": t2, "state": "leave"})
            assert event is None
            assert db.query(Event).filter(Event.camera_id == camera_id).count() == 0
    finally:
        with SessionLocal() as db:
            db.query(SensorReading).filter(SensorReading.node_id.in_([target_node, other_node])).delete(
                synchronize_session=False
            )
            db.commit()
        _cleanup_camera(camera_id)


def test_alert_dedupe_scoped_by_node_and_camera(monkeypatch):
    node_a = f"test-dedupe-a-{uuid.uuid4().hex[:6]}"
    node_b = f"test-dedupe-b-{uuid.uuid4().hex[:6]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000) + 5_000_000
    try:
        with SessionLocal() as db:
            for node_id in (node_a, node_b):
                db.add(
                    SensorNode(
                        node_id=node_id,
                        owner_id=owner_id,
                        online=True,
                        last_seen_ts_ms=now,
                        sampling_mode="normal",
                        updated_ts_ms=now,
                    )
                )
            db.commit()
            for node_id, ts in ((node_a, now), (node_a, now + 1000), (node_b, now + 2000)):
                ingest.ingest_telemetry(
                    db,
                    {
                        "node_id": node_id,
                        "ts_ms": ts,
                        "food_g": 10.0,
                        "water_g": 1500.0,
                        "temp_c": 99.0,
                        "humidity": 50.0,
                    },
                )
            alerts_a = db.query(Alert).filter(Alert.title == "室内温度过高", Alert.message.like(f"%{node_a}%")).all()
            alerts_b = db.query(Alert).filter(Alert.title == "室内温度过高", Alert.message.like(f"%{node_b}%")).all()
            assert len(alerts_a) == 1
            assert len(alerts_b) == 1

        camera_a = f"test-tip-a-{uuid.uuid4().hex[:6]}"
        camera_b = f"test-tip-b-{uuid.uuid4().hex[:6]}"
        target_node = f"test-tip-node-{uuid.uuid4().hex[:6]}"
        monkeypatch.setattr(settings, "sensor_node_id", target_node)
        base = 1_700_000_000_000 + (uuid.uuid4().int % 100_000_000)
        try:
            with SessionLocal() as db:
                for index, camera_id in enumerate((camera_a, camera_b)):
                    db.add(
                        Camera(
                            id=camera_id,
                            owner_id=owner_id,
                            name="水盆测试摄像头",
                            location="测试区域",
                            rtsp_url=None,
                            hls_url=None,
                            status="online",
                            created_ts_ms=int(time.time() * 1000),
                        )
                    )
                    t1 = base + index * 5000
                    t2 = t1 + 2000
                    db.add_all(
                        [
                            SensorReading(
                                owner_id=owner_id,
                                node_id=target_node,
                                ts_ms=t1,
                                food_g=400.0,
                                water_g=1200.0,
                                temp_c=24.0,
                                humidity=50.0,
                                sampling_mode="normal",
                            ),
                            SensorReading(
                                owner_id=owner_id,
                                node_id=target_node,
                                ts_ms=t2,
                                food_g=400.0,
                                water_g=1000.0,
                                temp_c=24.0,
                                humidity=50.0,
                                sampling_mode="normal",
                            ),
                        ]
                    )
                    db.commit()
                    payload = {
                        "camera_id": camera_id,
                        "ts_ms": t1,
                        "zone": "water",
                        "state": "enter",
                        "track_id": 30 + index,
                        "cat_id": "cat_a",
                        "identity": "confirmed",
                    }
                    ingest.ingest_ai_zone(db, payload)
                    event = ingest.ingest_ai_zone(db, {**payload, "ts_ms": t2, "state": "leave"})
                    assert event is None
                    assertion_payload = {
                        "event_id": f"evt-{camera_id}",
                        "camera_id": camera_id,
                        "category": "anomaly",
                        "event_type": "zone_intrusion",
                        "ts_ms": t2,
                    }
                    event = ingest.ingest_ai_event(db, assertion_payload)
                    assert ingest.ingest_ai_event(db, assertion_payload).id == event.id
                for camera_id in (camera_a, camera_b):
                    count = (
                        db.query(Alert).filter(Alert.title == "进入禁区", Alert.message.like(f"%{camera_id}%")).count()
                    )
                    assert count == 1
        finally:
            with SessionLocal() as db:
                db.query(SensorReading).filter(SensorReading.node_id == target_node).delete(synchronize_session=False)
                db.commit()
            _cleanup_camera(camera_a)
            _cleanup_camera(camera_b)
    finally:
        with SessionLocal() as db:
            db.query(SensorReading).filter(SensorReading.node_id.in_([node_a, node_b])).delete(
                synchronize_session=False
            )
            db.query(SensorNode).filter(SensorNode.node_id.in_([node_a, node_b])).delete(synchronize_session=False)
            db.commit()


def test_open_activity_prevents_false_inactivity_and_closes_on_restart():
    camera_id = f"test-open-activity-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    base = int(time.time() * 1000) + 10_000_000
    now = base + 10 * MS_PER_HOUR
    record_id = None
    try:
        with SessionLocal() as db:
            record = ActivityRecord(
                owner_id=owner_id,
                camera_id=camera_id,
                zone="food",
                cat_id=None,
                identity="uncertain",
                track_id="1",
                enter_ts_ms=base,
                leave_ts_ms=None,
                duration_s=None,
                created_ts_ms=base,
            )
            db.add(record)
            db.commit()
            db.refresh(record)
            record_id = record.id
            assert monitor.latest_activity_ts_ms(db, now) == now
            assert monitor.check_inactivity(db, now) == []
            assert close_open_activity_records(db) >= 1
            db.refresh(record)
            assert record.leave_ts_ms == base
            assert record.duration_s == 0.0
            alerts = monitor.check_inactivity(db, now)
            assert any(alert.title == "长时间未检测到活动" for alert in alerts)
    finally:
        if record_id is not None:
            with SessionLocal() as db:
                record = db.get(ActivityRecord, record_id)
                if record is not None:
                    db.delete(record)
                    db.commit()


def test_auto_rule_cooldown_and_pending_gate():
    device_id = f"test-rule-device-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000)
    rule_id = None
    try:
        with SessionLocal() as db:
            db.add(
                Device(
                    id=device_id,
                    owner_id=owner_id,
                    name="规则冷却测试设备",
                    device_type="smart_plug",
                    online=True,
                    state={"power": "off"},
                    last_seen_ts_ms=now,
                    created_ts_ms=now,
                )
            )
            db.add(DeviceAuthorization(device_id=device_id, authorized=True, updated_ts_ms=now))
            rule = AutoRule(
                owner_id=owner_id,
                device_id=device_id,
                description="湿度高开插座",
                condition={
                    "metric": "humidity",
                    "operator": ">=",
                    "value": 60,
                    "action": "turn_on",
                    "cooldown_s": 60,
                },
                enabled=True,
                created_ts_ms=now,
            )
            db.add(rule)
            db.commit()
            db.refresh(rule)
            rule_id = rule.id

            def own(results: list[dict]) -> list[dict]:
                return [item for item in results if item["device_id"] == device_id]

            assert len(own(execute_auto_rules(db, {"humidity": 70}, now_ms=now))) == 1
            assert db.query(ControlCommand).filter(ControlCommand.device_id == device_id).count() == 1
            assert own(execute_auto_rules(db, {"humidity": 70}, now_ms=now + 1000)) == []
            assert db.query(ControlCommand).filter(ControlCommand.device_id == device_id).count() == 1

            execute_auto_rules(db, {"humidity": 30}, now_ms=now + 2000)
            assert own(execute_auto_rules(db, {"humidity": 70}, now_ms=now + 3000)) == []
            assert len(own(execute_auto_rules(db, {"humidity": 70}, now_ms=now + 61_000))) == 1
            assert db.query(ControlCommand).filter(ControlCommand.device_id == device_id).count() == 2

            db.add(
                ControlCommand(
                    owner_id=owner_id,
                    command_id=f"cmd-pending-{uuid.uuid4().hex[:8]}",
                    device_id=device_id,
                    command="turn_on",
                    params={},
                    status="pending",
                    message="waiting for ack",
                    issued_ts_ms=now + 61_000,
                    acked_ts_ms=None,
                )
            )
            db.commit()
            assert own(execute_auto_rules(db, {"humidity": 70}, now_ms=now + 122_000)) == []
            assert db.query(ControlCommand).filter(ControlCommand.device_id == device_id).count() == 3
    finally:
        with SessionLocal() as db:
            db.query(ControlCommand).filter(ControlCommand.device_id == device_id).delete(synchronize_session=False)
            if rule_id is not None:
                rule = db.get(AutoRule, rule_id)
                if rule is not None:
                    db.delete(rule)
            auth = db.get(DeviceAuthorization, device_id)
            if auth is not None:
                db.delete(auth)
            device = db.get(Device, device_id)
            if device is not None:
                db.delete(device)
            db.commit()


def test_legacy_cat_filter_and_tracking_identity_ignored(client):
    camera_id = f"test-alias-cam-{uuid.uuid4().hex[:8]}"
    event_id = f"evt-alias-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000)
    try:
        with SessionLocal() as db:
            db.add(
                Camera(
                    id=camera_id,
                    owner_id=owner_id,
                    name="别名测试摄像头",
                    location="测试区域",
                    rtsp_url=None,
                    hls_url=None,
                    status="online",
                    created_ts_ms=now,
                )
            )
            db.add(
                Event(
                    id=event_id,
                    owner_id=owner_id,
                    camera_id=camera_id,
                    event_type="suspected_eating",
                    category="eating",
                    cat_id="cat_a",
                    identity="confirmed",
                    confidence=0.9,
                    start_ts_ms=now - 1000,
                    end_ts_ms=now,
                    weight_change_g=-10.0,
                    meta={},
                    created_ts_ms=now,
                )
            )
            db.commit()

        response = client.get(
            "/api/events",
            params={"camera_id": camera_id, "cat_id": "1"},
        )
        assert response.status_code == 200
        assert [item["id"] for item in response.json()] == [event_id]

        with SessionLocal() as db:
            tracking = ingest.ingest_ai_tracking(
                db,
                {
                    "camera_id": camera_id,
                    "ts_ms": now,
                    "frame_width": 640,
                    "frame_height": 480,
                    "detections": [
                        {
                            "track_id": 1,
                            "bbox": [0.1, 0.1, 0.2, 0.2],
                            "cat_id": "cat_a",
                            "identity": "confirmed",
                            "confidence": 0.9,
                        }
                    ],
                },
            )
        assert tracking is not None
        assert tracking["detections"][0]["cat_id"] is None
        assert tracking["detections"][0]["cat_name"] is None
        assert tracking["detections"][0]["identity"] == "uncertain"
    finally:
        _cleanup_camera(camera_id)
