import time

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import (
    Alert,
    AutoRule,
    ControlCommand,
    Device,
    DeviceAuthorization,
    DeviceLimit,
    Event,
)
from app.services import ingest
from app.services.event_engine import (
    detect_activity_drop,
    detect_inactivity,
    detect_water_bowl_tipped,
    should_confirm_feeding,
)
from app.services.rule_engine import evaluate_condition, execute_auto_rules
from tests.helpers import authenticate_demo, demo_user_id


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


def test_cat_crud_reference_images_and_register(client):
    created = client.post(
        "/api/cats",
        json={"name": "临时测试猫", "breed": "橘猫", "age": 1, "weight_kg": 4.0, "reference_images": []},
    )
    assert created.status_code == 201
    cat = created.json()
    cat_id = cat["id"]

    updated = client.put(f"/api/cats/{cat_id}", json={"name": "改名测试猫", "age": 2, "weight_kg": 4.3})
    assert updated.status_code == 200
    assert updated.json()["name"] == "改名测试猫"
    assert updated.json()["age"] == 2

    uploaded = client.post(
        f"/api/cats/{cat_id}/reference-images",
        files=[
            ("files", ("a.jpg", b"fake-jpeg-data", "image/jpeg")),
            ("files", ("b.png", b"fake-png-data", "image/png")),
        ],
    )
    assert uploaded.status_code == 200
    refs = uploaded.json()["reference_images"]
    assert len(refs) == 2
    assert all(path.startswith(f"storage/reference_images/{cat_id}/") for path in refs)

    unsupported = client.post(
        f"/api/cats/{cat_id}/reference-images",
        files=[("files", ("bad.svg", b"<svg/>", "image/svg+xml"))],
    )
    assert unsupported.status_code == 422

    deleted = client.delete(f"/api/cats/{cat_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/cats/{cat_id}").status_code == 404


def test_settings_and_roi(client):
    current = client.get("/api/settings")
    assert current.status_code == 200
    values = current.json()
    for key in (
        "temp_min_c",
        "temp_max_c",
        "humidity_min",
        "humidity_max",
        "food_low_g",
        "water_low_g",
        "offline_threshold_s",
        "recording_retention_days",
        "smoke_mv_threshold",
    ):
        assert key in values

    patched = client.patch(
        "/api/settings",
        json={"temp_max_c": 29.0, "food_low_g": 60.0, "recording_retention_days": 7},
    )
    assert patched.status_code == 200
    assert patched.json()["temp_max_c"] == 29.0
    assert patched.json()["food_low_g"] == 60.0
    assert client.get("/api/settings").json()["temp_max_c"] == 29.0

    roi = client.get("/api/settings/roi", params={"camera_id": "cam_bowls"})
    assert roi.status_code == 200
    assert "zones" in roi.json()

    zones = {
        "food": [0.15, 0.4, 0.3, 0.35],
        "water": [0.55, 0.4, 0.3, 0.35],
        "forbidden": [[0.0, 0.0, 0.2, 0.2]],
    }
    saved = client.put("/api/settings/roi", json={"camera_id": "cam_bowls", "zones": zones})
    assert saved.status_code == 200
    assert saved.json()["zones"] == zones
    assert client.get("/api/settings/roi", params={"camera_id": "cam_bowls"}).json()["zones"] == zones

    missing = client.put("/api/settings/roi", json={"camera_id": "missing_camera", "zones": {}})
    assert missing.status_code == 404


def test_auto_rules_crud(client):
    created = client.post(
        "/api/auto-rules",
        json={
            "device_id": "fan_living",
            "description": "测试自动规则",
            "condition": {"metric": "temp_c", "operator": ">=", "value": 28, "action": "turn_on"},
            "enabled": False,
        },
    )
    assert created.status_code == 201
    rule = created.json()
    rule_id = rule["id"]

    patched = client.patch(
        f"/api/auto-rules/{rule_id}",
        json={"description": "测试自动规则-更新", "enabled": True},
    )
    assert patched.status_code == 200
    assert patched.json()["description"] == "测试自动规则-更新"
    assert patched.json()["enabled"] is True

    deleted = client.delete(f"/api/auto-rules/{rule_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/auto-rules/{rule_id}").status_code == 404


def test_device_limits_reject_excess_commands(client):
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        db.query(ControlCommand).filter(ControlCommand.device_id == "feeder_01").delete()
        row = db.get(DeviceLimit, "feeder_01")
        if row is None:
            row = DeviceLimit(
                device_id="feeder_01", daily_operation_limit=None, single_feed_limit=None, updated_ts_ms=now
            )
            db.add(row)
        db.commit()

    limits = client.patch(
        "/api/devices/feeder_01/limits",
        json={"daily_operation_limit": 1, "single_feed_limit": 1},
    )
    assert limits.status_code == 200
    assert limits.json()["daily_operation_limit"] == 1
    assert limits.json()["single_feed_limit"] == 1

    too_many = client.post("/api/devices/feeder_01/commands", json={"command": "feed", "params": {"portions": 2}})
    assert too_many.status_code == 409
    assert "single feed limit" in too_many.json()["detail"]

    ok = client.post("/api/devices/feeder_01/commands", json={"command": "feed", "params": {"portions": 1}})
    assert ok.status_code == 201
    assert ok.json()["status"] == "success"

    daily_exceeded = client.post("/api/devices/feeder_01/commands", json={"command": "feed", "params": {"portions": 1}})
    assert daily_exceeded.status_code == 409
    assert "daily operation limit" in daily_exceeded.json()["detail"]

    history = client.get("/api/devices/feeder_01/commands").json()
    messages = [item["message"] for item in history]
    assert any("single feed limit" in msg for msg in messages)
    assert any("daily operation limit" in msg for msg in messages)


def test_rule_engine_authorization_gate_and_limits(client):
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        fan = db.get(Device, "fan_living")
        assert fan is not None
        auth = db.get(DeviceAuthorization, "fan_living")
        if auth is None:
            auth = DeviceAuthorization(device_id="fan_living", authorized=False, updated_ts_ms=now)
            db.add(auth)
        auth.authorized = False
        rule = AutoRule(
            device_id="fan_living",
            description="测试执行门控",
            condition={"metric": "temp_c", "operator": ">=", "value": 29, "action": "turn_on"},
            enabled=True,
            created_ts_ms=now,
        )
        db.add(rule)
        db.query(ControlCommand).filter(ControlCommand.device_id == "fan_living").delete()
        db.commit()
        rule_id = rule.id

        results = execute_auto_rules(db, {"temp_c": 35.0}, now_ms=now)
        assert not any(item["device_id"] == "fan_living" for item in results)

        auth.authorized = True
        db.commit()
        results = execute_auto_rules(db, {"temp_c": 35.0}, now_ms=now)
        assert any(item["device_id"] == "fan_living" and item["ok"] for item in results)
        count_after_allowed = db.query(ControlCommand).filter(ControlCommand.device_id == "fan_living").count()
        assert count_after_allowed >= 1

        auth.authorized = False
        db.commit()
        results = execute_auto_rules(db, {"temp_c": 35.0}, now_ms=now)
        assert not any(item["device_id"] == "fan_living" for item in results)
        assert db.query(ControlCommand).filter(ControlCommand.device_id == "fan_living").count() == count_after_allowed

        stored_rule = db.get(AutoRule, rule_id)
        if stored_rule:
            db.delete(stored_rule)
        db.commit()


def test_ac_temperature_manual_control_and_validation(client):
    device_id = "test-ac-temp"
    client.delete(f"/api/devices/{device_id}")
    created = client.post(
        "/api/devices",
        json={
            "id": device_id,
            "name": "空调温度测试",
            "device_type": "ac",
            "online": True,
            "state": {"power": "off", "target_temp_c": 26},
        },
    )
    assert created.status_code == 201
    try:
        opened = client.post(
            f"/api/devices/{device_id}/commands",
            json={"command": "turn_on", "params": {"target_temp_c": 24}},
        )
        assert opened.status_code == 201
        state = client.get(f"/api/devices/{device_id}").json()["state"]
        assert state == {"power": "on", "target_temp_c": 24}

        adjusted = client.post(
            f"/api/devices/{device_id}/commands",
            json={"command": "set_temperature", "params": {"target_temp_c": 20}},
        )
        assert adjusted.status_code == 201
        assert client.get(f"/api/devices/{device_id}").json()["state"]["target_temp_c"] == 20

        too_low = client.post(
            f"/api/devices/{device_id}/commands",
            json={"command": "set_temperature", "params": {"target_temp_c": 15}},
        )
        assert too_low.status_code == 409
        assert "between 16 and 30" in too_low.json()["detail"]
        too_high = client.post(
            f"/api/devices/{device_id}/commands",
            json={"command": "turn_on", "params": {"target_temp_c": 31}},
        )
        assert too_high.status_code == 409
        assert client.get(f"/api/devices/{device_id}").json()["state"]["target_temp_c"] == 20
    finally:
        client.delete(f"/api/devices/{device_id}")


def test_auto_rule_sustain_duration_and_action_params(client):
    device_id = "test-rule-sustain"
    client.delete(f"/api/devices/{device_id}")
    created = client.post(
        "/api/devices",
        json={
            "id": device_id,
            "name": "空调规则测试",
            "device_type": "ac",
            "online": True,
            "authorized": True,
            "state": {"power": "off", "target_temp_c": 26},
        },
    )
    assert created.status_code == 201
    rule = client.post(
        "/api/auto-rules",
        json={
            "device_id": device_id,
            "description": "温度高持续2分钟开空调",
            "condition": {
                "metric": "temp_c",
                "operator": ">=",
                "value": 30,
                "action": "turn_on",
                "sustain_s": 120,
                "params": {"target_temp_c": 24},
            },
            "enabled": True,
        },
    )
    assert rule.status_code == 201
    try:
        now = int(time.time() * 1000)
        with SessionLocal() as db:

            def own(items):
                return [item for item in items if item["device_id"] == device_id]

            assert own(execute_auto_rules(db, {"temp_c": 31.0}, now_ms=now, owner_id=demo_user_id())) == []
            assert own(execute_auto_rules(db, {"temp_c": 31.0}, now_ms=now + 60_000, owner_id=demo_user_id())) == []
            # 条件中断后重新计时
            assert own(execute_auto_rules(db, {"temp_c": 29.0}, now_ms=now + 70_000, owner_id=demo_user_id())) == []
            assert own(execute_auto_rules(db, {"temp_c": 31.0}, now_ms=now + 80_000, owner_id=demo_user_id())) == []
            triggered = own(execute_auto_rules(db, {"temp_c": 31.0}, now_ms=now + 200_000, owner_id=demo_user_id()))
            assert len(triggered) == 1 and triggered[0]["ok"] is True
            db.refresh(db.get(Device, device_id))
            state = db.get(Device, device_id).state
            assert state["power"] == "on"
            assert state["target_temp_c"] == 24
            command = (
                db.query(ControlCommand)
                .filter(ControlCommand.device_id == device_id)
                .order_by(ControlCommand.id.desc())
                .first()
            )
            assert command is not None
            assert command.params.get("target_temp_c") == 24
            assert command.params.get("source") == "auto"
    finally:
        client.delete(f"/api/devices/{device_id}")


def test_event_engine_rules():
    assert should_confirm_feeding(-5.0) is True
    assert should_confirm_feeding(-1.0) is False
    assert should_confirm_feeding(None) is False
    assert detect_water_bowl_tipped(-260.0) is True
    assert detect_water_bowl_tipped(-120.0, zone_event=True) is True
    assert detect_water_bowl_tipped(-10.0, zone_event=False) is False
    assert detect_inactivity(0, 2_000_000, 1_800_000) is True
    assert detect_inactivity(1_000_000, 2_000_000, 1_800_000) is False
    assert detect_activity_drop(2, 10) is True
    assert detect_activity_drop(8, 10) is False
    assert evaluate_condition({"metric": "temp_c", "operator": ">=", "value": 30}, {"temp_c": 31}) is True
    assert evaluate_condition({"metric": "temp_c", "operator": ">=", "value": 30}, {"temp_c": 20}) is False


def test_ingest_telemetry_and_ai_event(client):
    now = int(time.time() * 1000)
    event_id = f"evt-test-{now}"
    with SessionLocal() as db:
        reading = ingest.ingest_telemetry(
            db,
            {
                "node_id": "bowls-01",
                "ts_ms": now,
                "food_g": 50.0,
                "water_g": 100.0,
                "temp_c": 35.0,
                "humidity": 80.0,
                "sampling_mode": "normal",
            },
        )
        assert reading.id is not None
        assert db.query(Alert).filter(Alert.title == "室内温度过高").count() >= 1

        event = ingest.ingest_ai_event(
            db,
            {
                "event_id": event_id,
                "camera_id": "cam_bowls",
                "event_type": "anomaly_bowl_tipped",
                "category": "anomaly",
                "ts_ms": now,
                "start_ts_ms": now - 1000,
                "end_ts_ms": now,
                "confidence": 0.8,
            },
        )
        assert event is not None
        assert event.category == "anomaly"
        assert db.get(Event, event_id) is not None
        db.delete(event)
        db.query(Alert).filter(Alert.event_id == event_id).delete()
        db.commit()
