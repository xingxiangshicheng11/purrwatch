import time
import uuid

import pytest
from sqlalchemy import func

from app.database import SessionLocal, init_db
from app.models import ActivityRecord, Alert, Camera, Cat, Event, User
from app.services import ingest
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


@pytest.fixture
def identity_env():
    owner_id = demo_user_id()
    now = int(time.time() * 1000)
    camera_id = f"test-identity-cam-{uuid.uuid4().hex[:8]}"
    cat_name = f"自动身份测试猫-{uuid.uuid4().hex[:6]}"
    other_username = f"identity-other-{uuid.uuid4().hex[:8]}"
    other_cat_id = None
    other_user_id = None
    with SessionLocal() as db:
        cat = Cat(owner_id=owner_id, name=cat_name, reference_images=[], created_ts_ms=now)
        db.add(cat)
        db.add(
            Camera(
                id=camera_id,
                owner_id=owner_id,
                name="自动身份测试摄像头",
                location="测试区域",
                rtsp_url=None,
                hls_url=None,
                status="online",
                created_ts_ms=now,
            )
        )
        other_user = User(username=other_username, password_hash="test", role="user", created_ts_ms=now)
        db.add(other_user)
        db.flush()
        other_user_id = other_user.id
        other_cat = Cat(
            owner_id=other_user_id,
            name=f"他人猫-{uuid.uuid4().hex[:6]}",
            reference_images=[],
            created_ts_ms=now,
        )
        db.add(other_cat)
        db.commit()
        db.refresh(cat)
        db.refresh(other_cat)
        cat_id = cat.id
        other_cat_id = other_cat.id
    yield camera_id, cat_id, cat_name, other_cat_id
    for key in list(ingest._active_zones):
        if key[0] == camera_id:
            ingest._active_zones.pop(key, None)
    with SessionLocal() as db:
        db.query(Event).filter(Event.camera_id == camera_id).delete(synchronize_session=False)
        db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).delete(synchronize_session=False)
        camera = db.get(Camera, camera_id)
        if camera is not None:
            db.delete(camera)
        cat = db.get(Cat, cat_id)
        if cat is not None:
            db.delete(cat)
        if other_cat_id is not None:
            other_cat = db.get(Cat, other_cat_id)
            if other_cat is not None:
                db.delete(other_cat)
        if other_user_id is not None:
            user = db.get(User, other_user_id)
            if user is not None:
                db.delete(user)
        db.commit()


def test_ai_event_and_zone_resolve_confirmed_identity_in_auto_mode(identity_env):
    camera_id, cat_id, cat_name, other_cat_id = identity_env
    with SessionLocal() as db:
        by_id = ingest.ingest_ai_event(
            db,
            {
                "event_id": f"evt-auto-id-{uuid.uuid4().hex[:8]}",
                "camera_id": camera_id,
                "event_type": "suspected_eating",
                "category": "eating",
                "cat_id": str(cat_id),
                "identity": "confirmed",
                "ts_ms": 1_700_800_000_000,
            },
        )
        assert by_id is not None
        assert by_id.cat_id == str(cat_id)
        assert by_id.identity == "confirmed"

        by_name = ingest.ingest_ai_event(
            db,
            {
                "event_id": f"evt-auto-name-{uuid.uuid4().hex[:8]}",
                "camera_id": camera_id,
                "event_type": "suspected_drinking",
                "category": "drinking",
                "cat_name": cat_name,
                "identity": "confirmed",
                "ts_ms": 1_700_800_001_000,
            },
        )
        assert by_name is not None
        assert by_name.cat_id == str(cat_id)
        assert by_name.identity == "confirmed"

        invalid = ingest.ingest_ai_event(
            db,
            {
                "event_id": f"evt-auto-invalid-{uuid.uuid4().hex[:8]}",
                "camera_id": camera_id,
                "event_type": "suspected_eating",
                "category": "eating",
                "cat_id": str(other_cat_id),
                "identity": "confirmed",
                "ts_ms": 1_700_800_002_000,
            },
        )
        assert invalid is not None
        assert invalid.cat_id is None
        assert invalid.identity == "uncertain"

        enter = {
            "camera_id": camera_id,
            "ts_ms": 1_700_800_010_000,
            "zone": "forbidden",
            "state": "enter",
            "track_id": 88,
            "cat_id": str(cat_id),
            "identity": "confirmed",
        }
        ingest.ingest_ai_zone(db, enter)
        activity = db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).one()
        assert activity.cat_id == str(cat_id)
        assert activity.identity == "confirmed"
        event = ingest.ingest_ai_zone(db, {**enter, "ts_ms": 1_700_800_011_000, "state": "leave"})
        assert event is not None
        assert event.cat_id == str(cat_id)
        assert event.identity == "confirmed"


def test_ai_tracking_resolves_identity_and_cat_only_forces_unknown(identity_env, monkeypatch):
    camera_id, cat_id, cat_name, _ = identity_env
    payload = {
        "camera_id": camera_id,
        "ts_ms": 1_700_800_020_000,
        "frame_width": 640,
        "frame_height": 480,
        "detections": [
            {
                "track_id": 5,
                "bbox": [0.1, 0.1, 0.2, 0.2],
                "cat_id": str(cat_id),
                "cat_name": "不应采用的名称",
                "identity": "confirmed",
                "confidence": 0.9,
            }
        ],
    }
    with SessionLocal() as db:
        result = ingest.ingest_ai_tracking(db, payload)
    assert result is not None
    detection = result["detections"][0]
    assert detection["cat_id"] == str(cat_id)
    assert detection["cat_name"] == cat_name
    assert detection["identity"] == "confirmed"

    monkeypatch.setattr(ingest.app_settings, "ai_identity_mode", "cat_only")
    with SessionLocal() as db:
        forced = ingest.ingest_ai_tracking(db, {**payload, "ts_ms": 1_700_800_021_000})
    assert forced is not None
    detection = forced["detections"][0]
    assert detection["cat_id"] is None
    assert detection["cat_name"] is None
    assert detection["identity"] == "uncertain"


def test_cat_only_mode_forces_unknown_for_zone_and_event(identity_env, monkeypatch):
    camera_id, cat_id, _, _ = identity_env
    monkeypatch.setattr(ingest.app_settings, "ai_identity_mode", "cat_only")
    with SessionLocal() as db:
        event = ingest.ingest_ai_event(
            db,
            {
                "event_id": f"evt-cat-only-{uuid.uuid4().hex[:8]}",
                "camera_id": camera_id,
                "event_type": "suspected_eating",
                "category": "eating",
                "cat_id": str(cat_id),
                "identity": "confirmed",
                "ts_ms": 1_700_800_030_000,
            },
        )
        assert event is not None
        assert event.cat_id is None
        assert event.identity == "uncertain"

        enter = {
            "camera_id": camera_id,
            "ts_ms": 1_700_800_031_000,
            "zone": "forbidden",
            "state": "enter",
            "track_id": 91,
            "cat_id": str(cat_id),
            "identity": "confirmed",
        }
        ingest.ingest_ai_zone(db, enter)
        activity = db.query(ActivityRecord).filter(ActivityRecord.camera_id == camera_id).one()
        assert activity.cat_id is None
        assert activity.identity == "uncertain"
