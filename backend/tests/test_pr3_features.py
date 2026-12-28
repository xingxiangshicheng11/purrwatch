import time
import uuid

import pytest
from sqlalchemy import func

from app.config import settings
from app.database import SessionLocal, init_db
from app.models import ActivityRecord, Alert, Camera, Event, SensorNode, SensorReading
from app.services import ingest
from tests.helpers import demo_user_id

MS_PER_SECOND = 1000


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
def shared_zone_env(monkeypatch):
    camera_id = f"test-shared-cam-{uuid.uuid4().hex[:8]}"
    node_id = f"test-shared-node-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    monkeypatch.setattr(settings, "sensor_node_id", node_id)
    with SessionLocal() as db:
        db.add(
            Camera(
                id=camera_id,
                owner_id=owner_id,
                name="共享区域测试摄像头",
                location="测试区域",
                rtsp_url=None,
                hls_url=None,
                status="online",
                last_seen_ts_ms=int(time.time() * 1000),
                created_ts_ms=int(time.time() * 1000),
            )
        )
        db.commit()
    yield camera_id, node_id, owner_id
    with SessionLocal() as db:
        db.query(Event).filter(Event.camera_id == camera_id).delete(synchronize_session=False)
        db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).delete(synchronize_session=False)
        db.query(SensorReading).filter(SensorReading.node_id == node_id).delete(synchronize_session=False)
        camera = db.get(Camera, camera_id)
        if camera is not None:
            db.delete(camera)
        db.commit()
    for key in list(ingest._active_zones):
        if key[0] == camera_id:
            ingest._active_zones.pop(key, None)
    for key in list(ingest._zone_groups):
        if key[0] == camera_id:
            ingest._zone_groups.pop(key, None)


def _zone_payload(
    camera_id: str,
    ts_ms: int,
    zone: str,
    state: str,
    track_id: int,
    cat_id: str,
) -> dict:
    return {
        "camera_id": camera_id,
        "ts_ms": ts_ms,
        "zone": zone,
        "state": state,
        "track_id": track_id,
        "cat_id": cat_id,
        "identity": "confirmed",
        "confidence": 0.86,
    }


def test_shared_food_zone_generates_single_aggregate_event(shared_zone_env):
    camera_id, node_id, owner_id = shared_zone_env
    base = 1_700_000_000_000 + (uuid.uuid4().int % 100_000_000)
    t0 = base
    t1 = base + 10 * MS_PER_SECOND
    t2 = base + 20 * MS_PER_SECOND
    t3 = base + 30 * MS_PER_SECOND
    with SessionLocal() as db:
        db.add_all(
            [
                SensorReading(
                    owner_id=owner_id,
                    node_id=node_id,
                    ts_ms=t0,
                    food_g=400.0,
                    water_g=1200.0,
                    temp_c=24.0,
                    humidity=50.0,
                    sampling_mode="normal",
                ),
                SensorReading(
                    owner_id=owner_id,
                    node_id=node_id,
                    ts_ms=t3,
                    food_g=380.0,
                    water_g=1200.0,
                    temp_c=24.0,
                    humidity=50.0,
                    sampling_mode="normal",
                ),
            ]
        )
        db.commit()
        ingest.ingest_ai_zone(db, _zone_payload(camera_id, t0, "food", "enter", 1, "cat_a"))
        ingest.ingest_ai_zone(db, _zone_payload(camera_id, t1, "food", "enter", 2, "cat_b"))
        assert ingest.ingest_ai_zone(db, _zone_payload(camera_id, t2, "food", "leave", 1, "cat_a")) is None
        event = ingest.ingest_ai_zone(db, _zone_payload(camera_id, t3, "food", "leave", 2, "cat_b"))
        assert event is not None
        assert event.event_type == "suspected_eating"
        assert event.category == "eating"
        assert event.cat_id is None
        assert event.identity == "uncertain"
        assert event.weight_change_g == -20.0
        assert event.start_ts_ms == t0
        assert event.end_ts_ms == t3
        assert event.meta["shared"] is True
        assert event.meta["track_ids"] == [1, 2]
        assert event.meta["duration_s"] == 30.0
        assert db.query(Event).filter(Event.camera_id == camera_id).count() == 1

        activities = (
            db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).order_by(ActivityRecord.id).all()
        )
        assert len(activities) == 2
        assert all(item.cat_id is None for item in activities)
        assert all(item.identity == "uncertain" for item in activities)
        assert all(item.leave_ts_ms is not None for item in activities)
        assert [item.duration_s for item in activities] == [20.0, 20.0]


def test_shared_water_zone_creates_single_tipped_event(shared_zone_env):
    camera_id, node_id, owner_id = shared_zone_env
    base = 1_700_100_000_000 + (uuid.uuid4().int % 100_000_000)
    t0 = base
    t1 = base + 10 * MS_PER_SECOND
    t2 = base + 20 * MS_PER_SECOND
    t3 = base + 30 * MS_PER_SECOND
    with SessionLocal() as db:
        db.add_all(
            [
                SensorReading(
                    owner_id=owner_id,
                    node_id=node_id,
                    ts_ms=t0,
                    food_g=400.0,
                    water_g=1200.0,
                    temp_c=24.0,
                    humidity=50.0,
                    sampling_mode="normal",
                ),
                SensorReading(
                    owner_id=owner_id,
                    node_id=node_id,
                    ts_ms=t3,
                    food_g=400.0,
                    water_g=1000.0,
                    temp_c=24.0,
                    humidity=50.0,
                    sampling_mode="normal",
                ),
            ]
        )
        db.commit()
        ingest.ingest_ai_zone(db, _zone_payload(camera_id, t0, "water", "enter", 3, "cat_a"))
        ingest.ingest_ai_zone(db, _zone_payload(camera_id, t1, "water", "enter", 4, "cat_b"))
        assert ingest.ingest_ai_zone(db, _zone_payload(camera_id, t2, "water", "leave", 3, "cat_a")) is None
        event = ingest.ingest_ai_zone(db, _zone_payload(camera_id, t3, "water", "leave", 4, "cat_b"))
        assert event is not None
        assert event.event_type == "anomaly_bowl_tipped"
        assert event.category == "anomaly"
        assert event.cat_id is None
        assert event.identity == "uncertain"
        assert event.weight_change_g == -200.0
        assert event.meta["shared"] is True
        assert event.meta["track_ids"] == [3, 4]
        assert db.query(Event).filter(Event.camera_id == camera_id).count() == 1
        alert = db.query(Alert).filter(Alert.event_id == event.id, Alert.title == "疑似水盆倾倒").one()
        assert alert.level == "critical"


def test_generic_ai_event_ignores_cat_identity(shared_zone_env, monkeypatch):
    camera_id, _, _ = shared_zone_env
    monkeypatch.setattr(ingest.app_settings, "ai_identity_mode", "cat_only")
    with SessionLocal() as db:
        event = ingest.ingest_ai_event(
            db,
            {
                "event_id": f"evt-v1-{uuid.uuid4().hex[:8]}",
                "camera_id": camera_id,
                "event_type": "suspected_eating",
                "category": "eating",
                "cat_id": "cat_a",
                "identity": "confirmed",
                "confidence": 0.9,
                "ts_ms": 1_700_300_000_000,
            },
        )
        assert event is not None
        assert event.cat_id is None
        assert event.identity == "uncertain"


def test_duplicate_telemetry_is_idempotent_and_old_timestamp_does_not_regress_node():
    node_id = f"test-dup-node-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    now = int(time.time() * 1000) + 5_000_000
    try:
        with SessionLocal() as db:
            db.add(
                SensorNode(
                    node_id=node_id,
                    owner_id=owner_id,
                    name="去重节点",
                    location="测试区域",
                    online=True,
                    last_seen_ts_ms=0,
                    sampling_mode="normal",
                    updated_ts_ms=0,
                )
            )
            db.commit()
            payload = {
                "node_id": node_id,
                "ts_ms": now,
                "food_g": 400.0,
                "water_g": 1200.0,
                "temp_c": 24.0,
                "humidity": 50.0,
                "illuminance": 300.0,
            }
            first = ingest.ingest_telemetry(db, payload)
            second = ingest.ingest_telemetry(db, payload)
            assert first is not None and second is not None
            assert second.id == first.id
            assert db.query(SensorReading).filter(SensorReading.node_id == node_id).count() == 1

            older = ingest.ingest_telemetry(db, {**payload, "ts_ms": now - 5000, "food_g": 410.0})
            assert older is not None and older.id != first.id
            stored_node = db.get(SensorNode, node_id)
            assert stored_node is not None
            assert stored_node.last_seen_ts_ms == now
            assert db.query(SensorReading).filter(SensorReading.node_id == node_id).count() == 2
    finally:
        with SessionLocal() as db:
            db.query(SensorReading).filter(SensorReading.node_id == node_id).delete(synchronize_session=False)
            node = db.get(SensorNode, node_id)
            if node is not None:
                db.delete(node)
            db.commit()


def test_duplicate_zone_enter_is_ignored(shared_zone_env):
    camera_id, _, _ = shared_zone_env
    base = 1_700_200_000_000 + (uuid.uuid4().int % 100_000_000)
    with SessionLocal() as db:
        enter = _zone_payload(camera_id, base, "food", "enter", 7, "cat_a")
        ingest.ingest_ai_zone(db, enter)
        ingest.ingest_ai_zone(db, enter)
        activities = db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).all()
        assert len(activities) == 1
        ingest.ingest_ai_zone(db, _zone_payload(camera_id, base + 5000, "food", "leave", 7, "cat_a"))
        activity = db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).one()
        assert activity.leave_ts_ms == base + 5000
        assert activity.duration_s == 5.0
