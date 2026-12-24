import uuid

import pytest
from fastapi.testclient import TestClient

from app.database import SessionLocal, init_db
from app.main import app
from app.models import AutoRule, ControlCommand, Device, DeviceAuthorization, DeviceLimit
from tests.helpers import authenticate_demo


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


@pytest.fixture
def created_devices():
    device_ids: list[str] = []
    yield device_ids
    with SessionLocal() as db:
        for device_id in device_ids:
            db.query(AutoRule).filter(AutoRule.device_id == device_id).delete(synchronize_session=False)
            db.query(ControlCommand).filter(ControlCommand.device_id == device_id).delete(synchronize_session=False)
            db.query(DeviceLimit).filter(DeviceLimit.device_id == device_id).delete(synchronize_session=False)
            db.query(DeviceAuthorization).filter(DeviceAuthorization.device_id == device_id).delete(
                synchronize_session=False
            )
            device = db.get(Device, device_id)
            if device is not None:
                db.delete(device)
        db.commit()


def test_device_crud_custom_type_and_cascade_delete(client, created_devices):
    device_id = f"test-custom-{uuid.uuid4().hex[:8]}"
    created_devices.append(device_id)

    created = client.post(
        "/api/devices",
        json={
            "id": device_id,
            "name": "客厅空气净化器",
            "device_type": "air_purifier",
            "online": False,
            "state": {"power": "off", "mode": "auto"},
            "authorized": False,
        },
    )
    assert created.status_code == 201
    created_body = created.json()
    assert created_body["id"] == device_id
    assert created_body["name"] == "客厅空气净化器"
    assert created_body["device_type"] == "air_purifier"
    assert created_body["online"] is False
    assert created_body["state"] == {"power": "off", "mode": "auto"}
    assert created_body["authorized"] is False

    detail = client.get(f"/api/devices/{device_id}")
    assert detail.status_code == 200
    assert detail.json()["id"] == device_id

    patched = client.patch(
        f"/api/devices/{device_id}",
        json={"name": "卧室空气净化器", "state": {"power": "on", "mode": "sleep"}, "online": True},
    )
    assert patched.status_code == 200
    patched_body = patched.json()
    assert patched_body["name"] == "卧室空气净化器"
    assert patched_body["state"] == {"power": "on", "mode": "sleep"}
    assert patched_body["online"] is True
    assert patched_body["device_type"] == "air_purifier"

    replaced = client.put(f"/api/devices/{device_id}", json={"device_type": "smart_plug"})
    assert replaced.status_code == 200
    assert replaced.json()["device_type"] == "smart_plug"
    assert replaced.json()["name"] == "卧室空气净化器"

    command = client.post(
        f"/api/devices/{device_id}/commands",
        json={"command": "turn_on", "params": {}},
    )
    assert command.status_code == 201
    assert command.json()["status"] == "success"

    limits = client.patch(
        f"/api/devices/{device_id}/limits",
        json={"daily_operation_limit": 3},
    )
    assert limits.status_code == 200
    assert limits.json()["daily_operation_limit"] == 3

    authorization = client.patch(
        f"/api/devices/{device_id}/authorization",
        json={"authorized": True},
    )
    assert authorization.status_code == 200
    assert authorization.json()["authorized"] is True

    rule = client.post(
        "/api/auto-rules",
        json={
            "device_id": device_id,
            "description": "测试自定义设备规则",
            "condition": {"metric": "temp_c", "operator": ">=", "value": 30, "action": "turn_on"},
            "enabled": False,
        },
    )
    assert rule.status_code == 201
    rule_id = rule.json()["id"]

    deleted = client.delete(f"/api/devices/{device_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/devices/{device_id}").status_code == 404
    assert client.get(f"/api/devices/{device_id}/commands").status_code == 404
    assert client.get(f"/api/auto-rules/{rule_id}").status_code == 404

    with SessionLocal() as db:
        assert db.get(Device, device_id) is None
        assert db.get(DeviceAuthorization, device_id) is None
        assert db.get(DeviceLimit, device_id) is None
        assert db.query(ControlCommand).filter(ControlCommand.device_id == device_id).count() == 0
        assert db.query(AutoRule).filter(AutoRule.device_id == device_id).count() == 0


def test_device_create_auto_id_duplicate_and_validation(client, created_devices):
    created = client.post(
        "/api/devices",
        json={
            "name": "扫地机器人",
            "device_type": "robot_vacuum",
            "state": {"battery": 90},
        },
    )
    assert created.status_code == 201
    body = created.json()
    generated_id = body["id"]
    created_devices.append(generated_id)
    assert generated_id.startswith("dev-")
    assert body["online"] is False
    assert body["authorized"] is False
    assert body["device_type"] == "robot_vacuum"

    duplicate = client.post(
        "/api/devices",
        json={"id": generated_id, "name": "重复设备", "device_type": "fan"},
    )
    assert duplicate.status_code == 409

    bad_id = client.post(
        "/api/devices",
        json={"id": "bad/id with space", "name": "坏ID", "device_type": "fan"},
    )
    assert bad_id.status_code == 422

    empty_name = client.post("/api/devices", json={"name": "   ", "device_type": "fan"})
    assert empty_name.status_code == 422

    empty_type = client.post("/api/devices", json={"name": "测试设备", "device_type": "   "})
    assert empty_type.status_code == 422

    bad_state = client.post(
        "/api/devices",
        json={"name": "测试设备", "device_type": "fan", "state": ["bad"]},
    )
    assert bad_state.status_code == 422


def test_device_update_delete_not_found_and_validation(client, created_devices):
    device_id = f"test-err-{uuid.uuid4().hex[:8]}"
    created_devices.append(device_id)
    created = client.post(
        "/api/devices",
        json={"id": device_id, "name": "测试插座", "device_type": "smart_plug"},
    )
    assert created.status_code == 201

    assert client.patch("/api/devices/missing-device", json={"name": "x"}).status_code == 404
    assert client.put("/api/devices/missing-device", json={"name": "x"}).status_code == 404
    assert client.delete("/api/devices/missing-device").status_code == 404

    bad_name = client.patch(f"/api/devices/{device_id}", json={"name": "   "})
    assert bad_name.status_code == 422
    bad_type = client.patch(f"/api/devices/{device_id}", json={"device_type": "   "})
    assert bad_type.status_code == 422
    assert client.get(f"/api/devices/{device_id}").json()["name"] == "测试插座"

    deleted = client.delete(f"/api/devices/{device_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/devices/{device_id}").status_code == 404
