import os
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.database import SessionLocal, init_db
from app.main import app
from app.models import Event, Recording
from app.services.recording_manager import (
    resolve_storage_file,
    resolve_storage_path,
    run_recording_cleanup,
)
from app.services.settings_manager import get_settings, update_settings
from tests.helpers import authenticate_demo, demo_user_id

MS_PER_DAY = 24 * 3600 * 1000


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


@pytest.fixture
def temp_camera():
    camera_id = f"test-rec-{uuid.uuid4().hex[:8]}"
    yield camera_id
    with SessionLocal() as db:
        db.query(Recording).filter(Recording.camera_id == camera_id).delete(synchronize_session=False)
        db.query(Event).filter(Event.camera_id == camera_id).delete(synchronize_session=False)
        db.commit()


def test_recordings_file_endpoint_and_list_fields(client, tmp_path, monkeypatch, temp_camera):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    now = int(time.time() * 1000)
    relative_path = f"storage/recordings/{temp_camera}/2026-12-20/{temp_camera}_120000.mp4"
    file_path = tmp_path / "recordings" / temp_camera / "2026-12-20" / f"{temp_camera}_120000.mp4"
    file_path.parent.mkdir(parents=True)
    file_path.write_bytes(b"fake-mp4-data")

    owner_id = demo_user_id()
    with SessionLocal() as db:
        ready = Recording(
            owner_id=owner_id,
            camera_id=temp_camera,
            file_path=relative_path,
            start_ts_ms=now - 120_000,
            end_ts_ms=now,
            size_mb=0.1,
            status="ready",
        )
        deleted = Recording(
            owner_id=owner_id,
            camera_id=temp_camera,
            file_path=relative_path,
            start_ts_ms=now - 240_000,
            end_ts_ms=now - 120_000,
            size_mb=0.1,
            status="deleted",
        )
        db.add_all([ready, deleted])
        db.commit()
        db.refresh(ready)
        db.refresh(deleted)
        ready_id = ready.id
        deleted_id = deleted.id

    default_response = client.get("/api/recordings", params={"camera_id": temp_camera})
    assert default_response.status_code == 200
    items = default_response.json()
    assert [item["id"] for item in items] == [ready_id]
    item = items[0]
    assert item["available"] is True
    assert item["play_url"] == f"/api/recordings/{ready_id}/file"

    file_response = client.get(item["play_url"])
    assert file_response.status_code == 200
    assert file_response.content == b"fake-mp4-data"
    assert file_response.headers["content-type"].startswith("video/mp4")

    all_response = client.get("/api/recordings", params={"camera_id": temp_camera, "include_deleted": True})
    assert all_response.status_code == 200
    all_items = {entry["id"]: entry for entry in all_response.json()}
    assert set(all_items.keys()) == {ready_id, deleted_id}
    assert all_items[deleted_id]["available"] is False
    assert all_items[deleted_id]["play_url"] is None
    assert client.get(f"/api/recordings/{deleted_id}/file").status_code == 404


def test_recording_missing_file_and_unsafe_path(client, tmp_path, monkeypatch, temp_camera):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    now = int(time.time() * 1000)
    (tmp_path / "clips").mkdir()
    (tmp_path / "clips" / "escape.mp4").write_bytes(b"secret")

    owner_id = demo_user_id()
    with SessionLocal() as db:
        missing = Recording(
            owner_id=owner_id,
            camera_id=temp_camera,
            file_path="storage/recordings/does-not-exist.mp4",
            start_ts_ms=now - 120_000,
            end_ts_ms=now,
            size_mb=0.1,
            status="ready",
        )
        unsafe = Recording(
            owner_id=owner_id,
            camera_id=temp_camera,
            file_path="storage/recordings/../clips/escape.mp4",
            start_ts_ms=now - 240_000,
            end_ts_ms=now - 120_000,
            size_mb=0.1,
            status="ready",
        )
        db.add_all([missing, unsafe])
        db.commit()
        db.refresh(missing)
        db.refresh(unsafe)
        missing_id = missing.id
        unsafe_id = unsafe.id

    response = client.get("/api/recordings", params={"camera_id": temp_camera})
    assert response.status_code == 200
    items = {entry["id"]: entry for entry in response.json()}
    assert items[missing_id]["available"] is False
    assert items[missing_id]["play_url"] is None
    assert items[unsafe_id]["available"] is False
    assert items[unsafe_id]["play_url"] is None
    assert client.get(f"/api/recordings/{missing_id}/file").status_code == 404
    assert client.get(f"/api/recordings/{unsafe_id}/file").status_code == 404


def test_event_clip_available_and_file(client, tmp_path, monkeypatch, temp_camera):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    now = int(time.time() * 1000)
    event_id = f"evt-clip-{uuid.uuid4().hex[:8]}"
    missing_id = f"evt-missing-{uuid.uuid4().hex[:8]}"
    unsafe_id = f"evt-unsafe-{uuid.uuid4().hex[:8]}"
    clip_file = tmp_path / "clips" / f"{event_id}.mp4"
    clip_file.parent.mkdir(parents=True)
    clip_file.write_bytes(b"clip-mp4-data")
    (tmp_path / "recordings").mkdir(exist_ok=True)
    (tmp_path / "recordings" / "not-a-clip.mp4").write_bytes(b"secret")

    common = {
        "owner_id": demo_user_id(),
        "camera_id": temp_camera,
        "event_type": "suspected_eating",
        "category": "eating",
        "cat_id": "cat_a",
        "identity": "confirmed",
        "confidence": 0.9,
        "start_ts_ms": now - 2000,
        "end_ts_ms": now,
        "weight_change_g": -10.0,
        "meta": {},
        "created_ts_ms": now,
    }
    with SessionLocal() as db:
        db.add_all(
            [
                Event(
                    id=event_id,
                    clip_path=f"storage/clips/{event_id}.mp4",
                    **common,
                ),
                Event(
                    id=missing_id,
                    clip_path=f"storage/clips/{missing_id}.mp4",
                    **common,
                ),
                Event(
                    id=unsafe_id,
                    clip_path="storage/clips/../recordings/not-a-clip.mp4",
                    **common,
                ),
            ]
        )
        db.commit()

    response = client.get(f"/api/events/{event_id}/clip")
    assert response.status_code == 200
    body = response.json()
    assert body["event_id"] == event_id
    assert body["available"] is True
    assert body["clip_url"] == f"/api/events/{event_id}/clip/file"
    file_response = client.get(body["clip_url"])
    assert file_response.status_code == 200
    assert file_response.content == b"clip-mp4-data"
    assert file_response.headers["content-type"].startswith("video/mp4")

    missing_response = client.get(f"/api/events/{missing_id}/clip")
    assert missing_response.status_code == 200
    missing_body = missing_response.json()
    assert missing_body["available"] is False
    assert missing_body["clip_url"] is None
    assert client.get(f"/api/events/{missing_id}/clip/file").status_code == 404

    unsafe_response = client.get(f"/api/events/{unsafe_id}/clip")
    assert unsafe_response.status_code == 200
    unsafe_body = unsafe_response.json()
    assert unsafe_body["available"] is False
    assert unsafe_body["clip_url"] is None
    assert client.get(f"/api/events/{unsafe_id}/clip/file").status_code == 404


def test_run_recording_cleanup_marks_deleted_and_preserves_clips(tmp_path, monkeypatch, temp_camera):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    now = int(time.time() * 1000)
    old_seconds = (now - 10 * MS_PER_DAY) / 1000
    recordings_root = tmp_path / "recordings"
    expired_file = recordings_root / temp_camera / "old" / "expired.mp4"
    fresh_file = recordings_root / temp_camera / "new" / "fresh.mp4"
    orphan_file = recordings_root / temp_camera / "old" / "orphan.mp4"
    clip_file = tmp_path / "clips" / f"{temp_camera}.mp4"
    for path in (expired_file, fresh_file, orphan_file, clip_file):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"video-data")
    os.utime(fresh_file, (now / 1000, now / 1000))
    os.utime(orphan_file, (old_seconds, old_seconds))
    os.utime(clip_file, (old_seconds, old_seconds))

    owner_id = demo_user_id()
    with SessionLocal() as db:
        expired = Recording(
            owner_id=owner_id,
            camera_id=temp_camera,
            file_path=f"storage/recordings/{temp_camera}/old/expired.mp4",
            start_ts_ms=now - 10 * MS_PER_DAY - 60_000,
            end_ts_ms=now - 10 * MS_PER_DAY,
            size_mb=0.1,
            status="ready",
        )
        fresh = Recording(
            owner_id=owner_id,
            camera_id=temp_camera,
            file_path=f"storage/recordings/{temp_camera}/new/fresh.mp4",
            start_ts_ms=now - MS_PER_DAY - 60_000,
            end_ts_ms=now - MS_PER_DAY,
            size_mb=0.1,
            status="ready",
        )
        db.add_all([expired, fresh])
        db.commit()
        db.refresh(expired)
        db.refresh(fresh)

        result = run_recording_cleanup(db, now, retention_days=7)
        assert result["retention_days"] == 7
        assert result["updated_records"] == 1
        assert result["deleted_file_count"] == 2
        db.refresh(expired)
        db.refresh(fresh)
        assert expired.status == "deleted"
        assert fresh.status == "ready"

    assert not expired_file.exists()
    assert not orphan_file.exists()
    assert fresh_file.exists()
    assert clip_file.exists()


def test_recording_cleanup_uses_settings_retention_days(tmp_path, monkeypatch, temp_camera):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    now = int(time.time() * 1000)
    file_path = tmp_path / "recordings" / temp_camera / "2026-11-01" / "old.mp4"
    file_path.parent.mkdir(parents=True)
    file_path.write_bytes(b"old-data")

    with SessionLocal() as db:
        previous = get_settings(db)["recording_retention_days"]
        try:
            update_settings(db, {"recording_retention_days": 1}, now)
            record = Recording(
                owner_id=demo_user_id(),
                camera_id=temp_camera,
                file_path=f"storage/recordings/{temp_camera}/2026-11-01/old.mp4",
                start_ts_ms=now - 2 * MS_PER_DAY - 60_000,
                end_ts_ms=now - 2 * MS_PER_DAY,
                size_mb=0.1,
                status="ready",
            )
            db.add(record)
            db.commit()
            db.refresh(record)

            result = run_recording_cleanup(db, now)
            assert result["retention_days"] == 1
            db.refresh(record)
            assert record.status == "deleted"
        finally:
            update_settings(db, {"recording_retention_days": previous}, now)

    assert not file_path.exists()


def test_resolve_storage_path_blocks_escape(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", tmp_path)
    clip_file = tmp_path / "clips" / "ok.mp4"
    clip_file.parent.mkdir(parents=True)
    clip_file.write_bytes(b"ok")

    assert resolve_storage_file("storage/clips/ok.mp4", ("clips",)) == clip_file.resolve()
    assert resolve_storage_file("storage/clips/ok.mp4", ("recordings",)) is None
    assert resolve_storage_file("storage/recordings/../clips/ok.mp4", ("recordings",)) is None
    assert resolve_storage_path("../outside.mp4") is None
    assert resolve_storage_path("storage/../../outside.mp4") is None
