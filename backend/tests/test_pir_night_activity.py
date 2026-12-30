from __future__ import annotations

import time
import uuid
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, init_db
from app.main import app
from app.models import Alert, AppSetting, PirActivityRecord, SensorNode, SensorReading, User
from app.services import ingest
from app.services.pir_night import (
    PIR_ALERT_TITLE,
    PIR_GAP_MS,
    close_stale_pir_activities,
)
from app.services.settings_manager import update_settings
from app.services.time_utils import BEIJING_TZ


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


def _beijing_ms(year: int, month: int, day: int, hour: int, minute: int = 0, second: int = 0) -> int:
    return int(datetime(year, month, day, hour, minute, second, tzinfo=BEIJING_TZ).timestamp() * 1000)


def _create_owner_with_pir_node() -> tuple[int, str]:
    now = int(time.time() * 1000)
    username = f"pir-night-{uuid.uuid4().hex[:10]}"
    node_id = f"pir-01-n7-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        user = User(username=username, password_hash="test", role="user", created_ts_ms=now)
        db.add(user)
        db.flush()
        owner_id = int(user.id)
        db.add(
            SensorNode(
                node_id=node_id,
                owner_id=owner_id,
                name="PIR 夜间测试节点",
                location="测试环境",
                online=False,
                last_seen_ts_ms=None,
                sampling_mode="normal",
                updated_ts_ms=now,
            )
        )
        db.commit()
    return owner_id, node_id


def _cleanup_owner(owner_id: int) -> None:
    with SessionLocal() as db:
        db.query(Alert).filter(Alert.owner_id == owner_id).delete(synchronize_session=False)
        db.query(PirActivityRecord).filter(PirActivityRecord.owner_id == owner_id).delete(synchronize_session=False)
        db.query(SensorReading).filter(SensorReading.owner_id == owner_id).delete(synchronize_session=False)
        db.query(SensorNode).filter(SensorNode.owner_id == owner_id).delete(synchronize_session=False)
        db.query(AppSetting).filter(AppSetting.key == f"user:{owner_id}").delete(synchronize_session=False)
        user = db.get(User, owner_id)
        if user is not None:
            db.delete(user)
        db.commit()


def _send_pir(node_id: str, ts_ms: int, motion: bool) -> None:
    with SessionLocal() as db:
        ingest.ingest_telemetry(db, {"node_id": node_id, "ts_ms": ts_ms, "pir_motion": motion})


def _records(owner_id: int) -> list[PirActivityRecord]:
    with SessionLocal() as db:
        return (
            db.query(PirActivityRecord)
            .filter(PirActivityRecord.owner_id == owner_id)
            .order_by(PirActivityRecord.start_ts_ms.asc(), PirActivityRecord.id.asc())
            .all()
        )


def _alerts(owner_id: int) -> list[Alert]:
    with SessionLocal() as db:
        return db.query(Alert).filter(Alert.owner_id == owner_id, Alert.title == PIR_ALERT_TITLE).all()


def test_pir_night_episode_records_interval_and_single_alert():
    owner_id, node_id = _create_owner_with_pir_node()
    t0 = _beijing_ms(2026, 1, 2, 23, 0, 0)
    try:
        _send_pir(node_id, t0, True)
        _send_pir(node_id, t0 + 2000, True)
        _send_pir(node_id, t0 + 4000, False)
        _send_pir(node_id, t0 + 6000, True)

        records = _records(owner_id)
        alerts = _alerts(owner_id)
        assert len(records) == 1
        assert records[0].start_ts_ms == t0
        assert records[0].end_ts_ms is None
        assert records[0].last_true_ts_ms == t0 + 6000
        assert len(alerts) == 1
        assert alerts[0].level == "warning"
        assert alerts[0].read is False
        assert node_id in (alerts[0].message or "")
        assert "持续检测中只记录一条" in (alerts[0].message or "")

        _send_pir(node_id, t0 + 17000, False)
        records = _records(owner_id)
        alerts = _alerts(owner_id)
        assert records[0].end_ts_ms == t0 + 7000
        assert records[0].duration_s == 7.0
        assert len(alerts) == 1
        assert "持续 7 秒" in (alerts[0].message or "")
    finally:
        _cleanup_owner(owner_id)


def test_pir_night_alert_cooldown_and_new_episode_after_cooldown():
    owner_id, node_id = _create_owner_with_pir_node()
    t0 = _beijing_ms(2026, 1, 3, 23, 0, 0)
    try:
        _send_pir(node_id, t0, True)
        _send_pir(node_id, t0 + 15000, False)
        assert len(_records(owner_id)) == 1
        assert len(_alerts(owner_id)) == 1

        # 新活动区间超过 10s 间隔但仍在 60s 告警冷却内：记录区间，不重复弹告警
        _send_pir(node_id, t0 + 26000, True)
        assert len(_records(owner_id)) == 2
        assert _records(owner_id)[1].start_ts_ms == t0 + 26000
        assert len(_alerts(owner_id)) == 1
        _send_pir(node_id, t0 + 42000, False)
        assert _records(owner_id)[1].end_ts_ms == t0 + 27000

        # 超过 60s 冷却后的新活动区间重新发送一条告警
        _send_pir(node_id, t0 + 80000, True)
        assert len(_records(owner_id)) == 3
        assert len(_alerts(owner_id)) == 2
    finally:
        _cleanup_owner(owner_id)


def test_pir_night_disabled_and_custom_window():
    owner_id, node_id = _create_owner_with_pir_node()
    t_disabled = _beijing_ms(2026, 1, 4, 23, 0, 0)
    try:
        with SessionLocal() as db:
            update_settings(db, {"pir_night_enabled": False}, t_disabled, user_id=owner_id)
        _send_pir(node_id, t_disabled, True)
        assert _records(owner_id) == []
        assert _alerts(owner_id) == []

        with SessionLocal() as db:
            update_settings(
                db,
                {"pir_night_enabled": True, "pir_night_start": "01:00", "pir_night_end": "05:00"},
                t_disabled,
                user_id=owner_id,
            )
        outside = _beijing_ms(2026, 1, 5, 6, 0, 0)
        inside = _beijing_ms(2026, 1, 5, 3, 0, 0)
        _send_pir(node_id, outside, True)
        assert _records(owner_id) == []
        _send_pir(node_id, inside, True)
        records = _records(owner_id)
        assert len(records) == 1
        assert records[0].start_ts_ms == inside
        assert len(_alerts(owner_id)) == 1
        _send_pir(node_id, inside + PIR_GAP_MS + 2000, False)
        assert _records(owner_id)[0].end_ts_ms == inside + 1000
    finally:
        _cleanup_owner(owner_id)


def test_pir_night_stale_record_closed_by_monitor_helper():
    owner_id, node_id = _create_owner_with_pir_node()
    t0 = _beijing_ms(2026, 1, 6, 23, 30, 0)
    try:
        _send_pir(node_id, t0, True)
        with SessionLocal() as db:
            closed = close_stale_pir_activities(db, t0 + PIR_GAP_MS + 2000, owner_id=owner_id)
            assert len(closed) == 1
            assert closed[0].end_ts_ms == t0 + 1000
            assert closed[0].duration_s == 1.0
        assert len(_alerts(owner_id)) == 1
    finally:
        _cleanup_owner(owner_id)


def test_settings_and_pir_records_api():
    with TestClient(app) as client:
        username = f"pir-api-{uuid.uuid4().hex[:8]}"
        password = "testpass123"
        reg = client.post("/api/auth/register", json={"username": username, "password": password})
        assert reg.status_code == 201, reg.text
        token = reg.json()["access_token"]
        owner_id = int(reg.json()["user"]["id"])
        headers = {"Authorization": f"Bearer {token}"}
        node_id = f"pir-01-api-{uuid.uuid4().hex[:8]}"
        now = int(time.time() * 1000)
        try:
            with SessionLocal() as db:
                db.add(
                    SensorNode(
                        node_id=node_id,
                        owner_id=owner_id,
                        name="PIR API 测试节点",
                        location="测试环境",
                        online=False,
                        last_seen_ts_ms=None,
                        sampling_mode="normal",
                        updated_ts_ms=now,
                    )
                )
                db.commit()

            settings = client.get("/api/settings", headers=headers)
            assert settings.status_code == 200
            body = settings.json()
            assert body["pir_night_enabled"] is True
            assert body["pir_night_start"] == "22:00"
            assert body["pir_night_end"] == "07:00"

            bad_time = client.patch("/api/settings", headers=headers, json={"pir_night_start": "25:00"})
            assert bad_time.status_code == 422
            same_time = client.patch(
                "/api/settings",
                headers=headers,
                json={"pir_night_start": "22:00", "pir_night_end": "22:00"},
            )
            assert same_time.status_code == 422
            patched = client.patch(
                "/api/settings",
                headers=headers,
                json={"pir_night_start": "21:30", "pir_night_end": "06:30"},
            )
            assert patched.status_code == 200
            assert patched.json()["pir_night_start"] == "21:30"
            assert patched.json()["pir_night_end"] == "06:30"

            t0 = _beijing_ms(2026, 1, 7, 23, 0, 0)
            _send_pir(node_id, t0, True)
            _send_pir(node_id, t0 + 5000, False)
            listed = client.get(
                "/api/activity/pir-records",
                headers=headers,
                params={"from_ts_ms": t0 - 60_000, "to_ts_ms": t0 + 60_000},
            )
            assert listed.status_code == 200
            items = listed.json()
            assert len(items) == 1
            assert items[0]["node_id"] == node_id
            assert items[0]["start_ts_ms"] == t0
            assert items[0]["end_ts_ms"] is None

            other_name = f"pir-api-other-{uuid.uuid4().hex[:6]}"
            other = client.post("/api/auth/register", json={"username": other_name, "password": password})
            assert other.status_code == 201
            other_headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
            other_list = client.get("/api/activity/pir-records", headers=other_headers)
            assert other_list.status_code == 200
            assert other_list.json() == []
        finally:
            _cleanup_owner(owner_id)
            with SessionLocal() as db:
                other_user = (
                    db.query(User).filter(User.username == other_name).first() if "other_name" in locals() else None
                )
                if other_user is not None:
                    other_id = int(other_user.id)
                    db.delete(other_user)
                    db.query(AppSetting).filter(AppSetting.key == f"user:{other_id}").delete(synchronize_session=False)
                    db.commit()
