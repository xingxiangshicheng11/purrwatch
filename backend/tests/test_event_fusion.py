import time
import uuid

import pytest
from sqlalchemy import func

from app.database import SessionLocal, init_db
from app.models import ActivityRecord, Alert, Camera, Event, SensorReading
from app.services import ingest, monitor
from app.services.event_engine import (
    INACTIVITY_THRESHOLD_MS,
    detect_activity_drop,
    detect_water_bowl_tipped_in_zone,
)
from tests.helpers import demo_user_id

MS_PER_DAY = 24 * 3600 * 1000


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
def zone_env():
    camera_id = f"test-cam-{uuid.uuid4().hex[:8]}"
    node_id = f"test-node-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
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
        db.commit()
    yield camera_id, node_id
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


@pytest.fixture
def activity_camera():
    camera_id = f"test-cam-activity-{uuid.uuid4().hex[:8]}"
    owner_id = demo_user_id()
    yield camera_id, owner_id
    with SessionLocal() as db:
        db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).delete(synchronize_session=False)
        db.commit()


def _add_readings(db, node_id: str, t1: int, t2: int, water_before: float, water_after: float) -> None:
    db.add_all(
        [
            SensorReading(
                node_id=node_id,
                ts_ms=t1,
                food_g=400.0,
                water_g=water_before,
                temp_c=24.0,
                humidity=50.0,
                sampling_mode="normal",
            ),
            SensorReading(
                node_id=node_id,
                ts_ms=t2,
                food_g=400.0,
                water_g=water_after,
                temp_c=24.0,
                humidity=50.0,
                sampling_mode="normal",
            ),
        ]
    )
    db.commit()


def _zone_payload(camera_id: str, ts_ms: int, zone: str, state: str, track_id: int = 12) -> dict:
    return {
        "camera_id": camera_id,
        "ts_ms": ts_ms,
        "zone": zone,
        "state": state,
        "track_id": track_id,
        "cat_id": None,
        "identity": "uncertain",
        "confidence": 0.86,
    }


def test_water_zone_bowl_tipped_fusion_and_activity_record(zone_env):
    camera_id, node_id = zone_env
    now = int(time.time() * 1000)
    t1 = now + 30_000
    t2 = t1 + 30_000
    with SessionLocal() as db:
        _add_readings(db, node_id, t1, t2, 1200.0, 1050.0)
        assert ingest.ingest_ai_zone(db, _zone_payload(camera_id, t1, "water", "enter")) is None
        activity = db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).one()
        assert activity.zone == "water"
        assert activity.cat_id is None
        assert activity.identity == "uncertain"
        assert activity.enter_ts_ms == t1
        assert activity.leave_ts_ms is None

        event = ingest.ingest_ai_zone(db, _zone_payload(camera_id, t2, "water", "leave"))
        assert event is not None
        assert event.event_type == "anomaly_bowl_tipped"
        assert event.category == "anomaly"
        assert event.weight_change_g == -150.0
        assert event.cat_id is None
        assert event.identity == "uncertain"
        assert event.start_ts_ms == t1
        assert event.end_ts_ms == t2

        db.refresh(activity)
        assert activity.leave_ts_ms == t2
        assert activity.duration_s == 30.0

        alerts = db.query(Alert).filter(Alert.title == "疑似水盆倾倒", Alert.event_id == event.id).all()
        assert len(alerts) == 1
        assert alerts[0].level == "critical"
        assert "150.0" in (alerts[0].message or "")
        assert db.query(Event).filter(Event.camera_id == camera_id).count() == 1


def test_water_zone_normal_drinking_still_works(zone_env):
    camera_id, node_id = zone_env
    now = int(time.time() * 1000)
    t1 = now + 90_000
    t2 = t1 + 20_000
    with SessionLocal() as db:
        _add_readings(db, node_id, t1, t2, 1200.0, 1170.0)
        ingest.ingest_ai_zone(db, _zone_payload(camera_id, t1, "water", "enter"))
        event = ingest.ingest_ai_zone(db, _zone_payload(camera_id, t2, "water", "leave"))
        assert event is not None
        assert event.event_type == "suspected_drinking"
        assert event.category == "drinking"
        assert event.weight_change_g == -30.0
        assert db.query(Alert).filter(Alert.event_id == event.id).count() == 0


def test_water_zone_small_drop_creates_no_event(zone_env):
    camera_id, node_id = zone_env
    now = int(time.time() * 1000)
    t1 = now + 150_000
    t2 = t1 + 10_000
    with SessionLocal() as db:
        _add_readings(db, node_id, t1, t2, 1200.0, 1198.0)
        ingest.ingest_ai_zone(db, _zone_payload(camera_id, t1, "water", "enter"))
        event = ingest.ingest_ai_zone(db, _zone_payload(camera_id, t2, "water", "leave"))
        assert event is None
        activity = db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).one()
        assert activity.leave_ts_ms == t2
        assert activity.duration_s == 10.0


def test_food_and_forbidden_zone_only_single_fusion_events(zone_env):
    camera_id, node_id = zone_env
    now = int(time.time() * 1000)
    t1 = now + 240_000
    t2 = t1 + 20_000
    t3 = t2 + 10_000
    t4 = t3 + 10_000
    with SessionLocal() as db:
        db.add_all(
            [
                SensorReading(
                    node_id=node_id,
                    ts_ms=t1,
                    food_g=400.0,
                    water_g=1200.0,
                    temp_c=24.0,
                    humidity=50.0,
                    sampling_mode="normal",
                ),
                SensorReading(
                    node_id=node_id,
                    ts_ms=t2,
                    food_g=380.0,
                    water_g=1200.0,
                    temp_c=24.0,
                    humidity=50.0,
                    sampling_mode="normal",
                ),
            ]
        )
        db.commit()
        assert ingest.ingest_ai_zone(db, _zone_payload(camera_id, t1, "food", "enter", 21)) is None
        food_event = ingest.ingest_ai_zone(db, _zone_payload(camera_id, t2, "food", "leave", 21))
        assert food_event is not None
        assert food_event.event_type == "suspected_eating"
        assert food_event.weight_change_g == -20.0
        assert ingest.ingest_ai_zone(db, _zone_payload(camera_id, t3, "forbidden", "enter", 22)) is None
        intrusion_event = ingest.ingest_ai_zone(db, _zone_payload(camera_id, t4, "forbidden", "leave", 22))
        assert intrusion_event is not None
        assert intrusion_event.event_type == "zone_intrusion"
        events = db.query(Event).filter(Event.camera_id == camera_id).all()
        assert sorted(event.event_type for event in events) == ["suspected_eating", "zone_intrusion"]
        alerts = db.query(Alert).filter(Alert.event_id == intrusion_event.id).all()
        assert len(alerts) == 1
        assert alerts[0].title == "进入禁区"


def test_inactivity_reminder_dedupe_and_recovery(activity_camera):
    camera_id, owner_id = activity_camera
    base = int(time.time() * 1000)
    with SessionLocal() as db:
        db.add(
            ActivityRecord(
                owner_id=owner_id,
                camera_id=camera_id,
                zone="food",
                cat_id=None,
                identity="uncertain",
                track_id="12",
                enter_ts_ms=base,
                leave_ts_ms=base + 1000,
                duration_s=1.0,
                created_ts_ms=base,
            )
        )
        db.commit()

        first_check = base + INACTIVITY_THRESHOLD_MS + 60_000
        alerts = monitor.check_inactivity(db, first_check)
        assert len(alerts) == 1
        assert alerts[0].title == "长时间未检测到活动"
        assert alerts[0].level == "warning"
        assert "6 小时" in (alerts[0].message or "")
        assert monitor.check_inactivity(db, first_check + 60_000) == []

        new_activity_ts = first_check + 120_000
        db.add(
            ActivityRecord(
                owner_id=owner_id,
                camera_id=camera_id,
                zone="food",
                cat_id=None,
                identity="uncertain",
                track_id="12",
                enter_ts_ms=new_activity_ts,
                leave_ts_ms=new_activity_ts + 1000,
                duration_s=1.0,
                created_ts_ms=new_activity_ts,
            )
        )
        db.commit()
        assert monitor.check_inactivity(db, new_activity_ts + 60_000) == []

        later_check = new_activity_ts + INACTIVITY_THRESHOLD_MS + 60_000
        second_alerts = monitor.check_inactivity(db, later_check)
        assert len(second_alerts) == 1
        assert second_alerts[0].id != alerts[0].id


def test_activity_drop_reminder_and_dedupe(activity_camera):
    camera_id, owner_id = activity_camera
    base = int(time.time() * 1000)
    with SessionLocal() as db:
        for day in range(1, 8):
            ts = base - day * MS_PER_DAY - 3600_000
            db.add(
                ActivityRecord(
                    owner_id=owner_id,
                    camera_id=camera_id,
                    zone="food",
                    cat_id=None,
                    identity="uncertain",
                    track_id="12",
                    enter_ts_ms=ts,
                    leave_ts_ms=ts + 1000,
                    duration_s=1.0,
                    created_ts_ms=ts,
                )
            )
        db.commit()

        alerts = monitor.check_activity_drop(db, base)
        assert len(alerts) == 1
        assert alerts[0].title == "活动量明显下降"
        assert alerts[0].level == "warning"
        assert "50%" in (alerts[0].message or "")
        assert monitor.check_activity_drop(db, base + 3600_000) == []


def test_activity_drop_does_not_alert_without_baseline_or_when_normal(activity_camera):
    camera_id, owner_id = activity_camera
    base = int(time.time() * 1000)
    with SessionLocal() as db:
        assert monitor.check_activity_drop(db, base) == []

        for day in range(1, 8):
            ts = base - day * MS_PER_DAY - 3600_000
            db.add(
                ActivityRecord(
                    owner_id=owner_id,
                    camera_id=camera_id,
                    zone="food",
                    cat_id=None,
                    identity="uncertain",
                    track_id="12",
                    enter_ts_ms=ts,
                    leave_ts_ms=ts + 1000,
                    duration_s=1.0,
                    created_ts_ms=ts,
                )
            )
        db.add(
            ActivityRecord(
                owner_id=owner_id,
                camera_id=camera_id,
                zone="food",
                cat_id=None,
                identity="uncertain",
                track_id="12",
                enter_ts_ms=base - 1000,
                leave_ts_ms=base,
                duration_s=1.0,
                created_ts_ms=base,
            )
        )
        db.commit()
        assert monitor.check_activity_drop(db, base) == []


def test_event_engine_p0_2_thresholds():
    assert detect_water_bowl_tipped_in_zone(-100.0) is True
    assert detect_water_bowl_tipped_in_zone(-99.9) is False
    assert detect_water_bowl_tipped_in_zone(None) is False
    assert detect_activity_drop(5, 10.0) is True
    assert detect_activity_drop(6, 10.0) is False
    assert detect_activity_drop(0, 0.0) is False
