import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import ActivityRecord, Event
from app.services.time_utils import BEIJING_TZ
from tests.helpers import authenticate_demo, demo_user_id


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


@pytest.fixture
def camera_id():
    cam = f"test-history-{uuid.uuid4().hex[:8]}"
    yield cam
    with SessionLocal() as db:
        db.query(Event).filter(Event.camera_id == cam).delete(synchronize_session=False)
        db.query(ActivityRecord).filter(ActivityRecord.camera_id == cam).delete(synchronize_session=False)
        db.commit()


def test_events_history_filters_and_pagination(client, camera_id):
    cat_a = f"cat-a-{uuid.uuid4().hex[:6]}"
    cat_b = f"cat-b-{uuid.uuid4().hex[:6]}"
    base = 1_700_000_000_000
    event_ids = [f"evt-hist-{uuid.uuid4().hex[:8]}" for _ in range(3)]
    owner_id = demo_user_id()
    with SessionLocal() as db:
        db.add_all(
            [
                Event(
                    id=event_ids[0],
                    owner_id=owner_id,
                    camera_id=camera_id,
                    event_type="suspected_eating",
                    category="eating",
                    cat_id=cat_a,
                    identity="confirmed",
                    confidence=0.9,
                    start_ts_ms=base + 1000,
                    end_ts_ms=base + 2000,
                    weight_change_g=-10.0,
                    meta={},
                    created_ts_ms=base,
                ),
                Event(
                    id=event_ids[1],
                    owner_id=owner_id,
                    camera_id=camera_id,
                    event_type="suspected_drinking",
                    category="drinking",
                    cat_id=cat_a,
                    identity="confirmed",
                    confidence=0.8,
                    start_ts_ms=base + 5000,
                    end_ts_ms=base + 6000,
                    weight_change_g=-30.0,
                    meta={},
                    created_ts_ms=base,
                ),
                Event(
                    id=event_ids[2],
                    owner_id=owner_id,
                    camera_id=camera_id,
                    event_type="anomaly_bowl_tipped",
                    category="anomaly",
                    cat_id=cat_b,
                    identity="confirmed",
                    confidence=0.7,
                    start_ts_ms=base + 9000,
                    end_ts_ms=base + 10000,
                    weight_change_g=-150.0,
                    meta={},
                    created_ts_ms=base,
                ),
            ]
        )
        db.commit()

    by_cat = client.get("/api/events", params={"camera_id": camera_id, "cat_id": cat_a})
    assert by_cat.status_code == 200
    assert [item["id"] for item in by_cat.json()] == [event_ids[1], event_ids[0]]

    overlap = client.get(
        "/api/events",
        params={"camera_id": camera_id, "from_ts_ms": base + 5500, "to_ts_ms": base + 7000},
    )
    assert overlap.status_code == 200
    assert [item["id"] for item in overlap.json()] == [event_ids[1]]

    paged = client.get("/api/events", params={"camera_id": camera_id, "limit": 1, "offset": 1})
    assert paged.status_code == 200
    assert [item["id"] for item in paged.json()] == [event_ids[1]]

    invalid = client.get(
        "/api/events",
        params={"camera_id": camera_id, "from_ts_ms": base + 100, "to_ts_ms": base},
    )
    assert invalid.status_code == 422


def test_activity_records_filters_and_pagination(client, camera_id):
    cat_a = f"cat-a-{uuid.uuid4().hex[:6]}"
    cat_b = f"cat-b-{uuid.uuid4().hex[:6]}"
    base = 1_700_100_000_000
    owner_id = demo_user_id()
    with SessionLocal() as db:
        records = [
            ActivityRecord(
                owner_id=owner_id,
                camera_id=camera_id,
                zone="food",
                cat_id=cat_a,
                identity="confirmed",
                track_id="1",
                enter_ts_ms=base + 1000,
                leave_ts_ms=base + 11000,
                duration_s=10.0,
                created_ts_ms=base,
            ),
            ActivityRecord(
                owner_id=owner_id,
                camera_id=camera_id,
                zone="water",
                cat_id=cat_a,
                identity="confirmed",
                track_id="2",
                enter_ts_ms=base + 20000,
                leave_ts_ms=None,
                duration_s=None,
                created_ts_ms=base,
            ),
            ActivityRecord(
                owner_id=owner_id,
                camera_id=camera_id,
                zone="food",
                cat_id=cat_b,
                identity="confirmed",
                track_id="3",
                enter_ts_ms=base + 30000,
                leave_ts_ms=base + 35000,
                duration_s=5.0,
                created_ts_ms=base,
            ),
        ]
        db.add_all(records)
        db.commit()
        record_ids = [record.id for record in records]

    all_items = client.get("/api/activity/records", params={"camera_id": camera_id})
    assert all_items.status_code == 200
    payload = all_items.json()
    assert [item["id"] for item in payload] == [record_ids[2], record_ids[1], record_ids[0]]
    assert payload[1]["leave_ts_ms"] is None
    assert payload[0]["duration_s"] == 5.0

    by_cat = client.get("/api/activity/records", params={"camera_id": camera_id, "cat_id": cat_a})
    assert [item["id"] for item in by_cat.json()] == [record_ids[1], record_ids[0]]

    by_zone = client.get("/api/activity/records", params={"camera_id": camera_id, "zone": "food"})
    assert [item["id"] for item in by_zone.json()] == [record_ids[2], record_ids[0]]

    overlap = client.get(
        "/api/activity/records",
        params={"camera_id": camera_id, "from_ts_ms": base + 15000, "to_ts_ms": base + 25000},
    )
    assert [item["id"] for item in overlap.json()] == [record_ids[1]]

    paged = client.get("/api/activity/records", params={"camera_id": camera_id, "limit": 1, "offset": 1})
    assert [item["id"] for item in paged.json()] == [record_ids[1]]

    invalid = client.get(
        "/api/activity/records",
        params={"camera_id": camera_id, "from_ts_ms": base + 100, "to_ts_ms": base},
    )
    assert invalid.status_code == 422


def _ts(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def test_activity_summary_buckets_totals_and_filters(client, camera_id):
    cat_a = f"cat-a-{uuid.uuid4().hex[:6]}"
    cat_b = f"cat-b-{uuid.uuid4().hex[:6]}"
    start_dt = datetime(2026, 1, 1, 0, 0, 0, tzinfo=BEIJING_TZ)
    end_dt = datetime(2026, 1, 2, 23, 59, 59, tzinfo=BEIJING_TZ)
    t1 = datetime(2026, 1, 1, 10, 0, 0, tzinfo=BEIJING_TZ)
    t1b = datetime(2026, 1, 1, 11, 0, 0, tzinfo=BEIJING_TZ)
    t2 = datetime(2026, 1, 2, 11, 0, 0, tzinfo=BEIJING_TZ)
    owner_id = demo_user_id()
    with SessionLocal() as db:
        db.add_all(
            [
                ActivityRecord(
                    owner_id=owner_id,
                    camera_id=camera_id,
                    zone="food",
                    cat_id=cat_a,
                    identity="confirmed",
                    track_id="1",
                    enter_ts_ms=_ts(t1),
                    leave_ts_ms=_ts(t1) + 10_000,
                    duration_s=10.0,
                    created_ts_ms=_ts(t1),
                ),
                ActivityRecord(
                    owner_id=owner_id,
                    camera_id=camera_id,
                    zone="food",
                    cat_id=cat_a,
                    identity="confirmed",
                    track_id="1",
                    enter_ts_ms=_ts(t1b),
                    leave_ts_ms=_ts(t1b) + 5_000,
                    duration_s=5.0,
                    created_ts_ms=_ts(t1b),
                ),
                ActivityRecord(
                    owner_id=owner_id,
                    camera_id=camera_id,
                    zone="water",
                    cat_id=cat_b,
                    identity="confirmed",
                    track_id="2",
                    enter_ts_ms=_ts(t2),
                    leave_ts_ms=_ts(t2) + 20_000,
                    duration_s=20.0,
                    created_ts_ms=_ts(t2),
                ),
            ]
        )
        db.commit()

    params = {
        "camera_id": camera_id,
        "from_ts_ms": _ts(start_dt),
        "to_ts_ms": _ts(end_dt),
        "bucket": "day",
    }
    response = client.get("/api/activity/summary", params=params)
    assert response.status_code == 200
    summary = response.json()
    assert summary["bucket"] == "day"
    assert summary["from_ts_ms"] == _ts(start_dt)
    assert summary["to_ts_ms"] == _ts(end_dt)
    assert summary["total_count"] == 3
    assert summary["total_duration_s"] == 35.0
    assert summary["counts_by_zone"] == {"food": 2, "water": 1}
    assert summary["counts_by_cat"] == {cat_a: 2, cat_b: 1}
    buckets = summary["buckets"]
    assert len(buckets) == 2
    assert buckets[0]["count"] == 2
    assert buckets[0]["total_duration_s"] == 15.0
    assert buckets[0]["counts_by_zone"] == {"food": 2}
    assert buckets[1]["count"] == 1
    assert buckets[1]["total_duration_s"] == 20.0
    assert buckets[1]["counts_by_zone"] == {"water": 1}
    assert buckets[0]["bucket_start_ts_ms"] < buckets[1]["bucket_start_ts_ms"]

    filtered = client.get("/api/activity/summary", params={**params, "cat_id": cat_a, "zone": "food"})
    assert filtered.status_code == 200
    filtered_summary = filtered.json()
    assert filtered_summary["total_count"] == 2
    assert filtered_summary["total_duration_s"] == 15.0
    assert filtered_summary["counts_by_zone"] == {"food": 2}
    assert filtered_summary["counts_by_cat"] == {cat_a: 2}
    assert filtered_summary["buckets"][0]["count"] == 2
    assert filtered_summary["buckets"][1]["count"] == 0

    invalid = client.get(
        "/api/activity/summary",
        params={"camera_id": camera_id, "from_ts_ms": _ts(end_dt), "to_ts_ms": _ts(start_dt)},
    )
    assert invalid.status_code == 422

    invalid_bucket = client.get(
        "/api/activity/summary",
        params={"camera_id": camera_id, "bucket": "week"},
    )
    assert invalid_bucket.status_code == 422

    too_many = client.get(
        "/api/activity/summary",
        params={"camera_id": camera_id, "from_ts_ms": 0, "to_ts_ms": _ts(end_dt), "bucket": "hour"},
    )
    assert too_many.status_code == 422
