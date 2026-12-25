import uuid

import pytest
from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app
from tests.helpers import authenticate_demo


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


def test_device_limits_return_used_today(client):
    device_id = f"test-limit-{uuid.uuid4().hex[:8]}"
    created = client.post(
        "/api/devices",
        json={
            "id": device_id,
            "name": "限制统计测试设备",
            "device_type": "pet_feeder",
            "online": True,
            "state": {"power": "on"},
        },
    )
    assert created.status_code == 201
    try:
        initial = client.get(f"/api/devices/{device_id}/limits")
        assert initial.status_code == 200
        assert initial.json()["used_today"] == 0

        updated = client.patch(
            f"/api/devices/{device_id}/limits",
            json={"daily_operation_limit": 3, "single_feed_limit": 1},
        )
        assert updated.status_code == 200
        assert updated.json()["used_today"] == 0

        command = client.post(
            f"/api/devices/{device_id}/commands",
            json={"command": "feed", "params": {"portions": 1}},
        )
        assert command.status_code == 201
        assert command.json()["status"] == "success"

        after = client.get(f"/api/devices/{device_id}/limits")
        assert after.status_code == 200
        assert after.json()["used_today"] == 1

        patched = client.patch(f"/api/devices/{device_id}/limits", json={"daily_operation_limit": 2})
        assert patched.status_code == 200
        assert patched.json()["used_today"] == 1
    finally:
        client.delete(f"/api/devices/{device_id}")
