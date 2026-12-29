import uuid
from datetime import datetime

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Alert, ControlCommand, Device, DeviceAuthorization, User
from app.services.time_utils import BEIJING_TZ


def _register(client: TestClient) -> tuple[str, int, dict[str, str]]:
    username = f"date_{uuid.uuid4().hex[:8]}"
    res = client.post("/api/auth/register", json={"username": username, "password": "pass123456"})
    assert res.status_code == 201, res.text
    body = res.json()
    return username, body["user"]["id"], {"Authorization": f"Bearer {body['access_token']}"}


def test_alert_and_command_date_filters():
    day1 = datetime(2026, 5, 1, 0, 0, 0, tzinfo=BEIJING_TZ)
    day2 = datetime(2026, 5, 2, 0, 0, 0, tzinfo=BEIJING_TZ)
    ts1 = int(day1.timestamp() * 1000)
    ts2 = int(day2.timestamp() * 1000)
    with TestClient(app) as client:
        username, user_id, headers = _register(client)
        device_id = f"date-dev-{uuid.uuid4().hex[:8]}"
        created = client.post(
            "/api/devices",
            json={"id": device_id, "name": "日期筛选测试设备", "device_type": "fan", "online": True},
            headers=headers,
        )
        assert created.status_code == 201, created.text
        try:
            with SessionLocal() as db:
                db.add(
                    Alert(
                        owner_id=user_id,
                        event_id=None,
                        level="warning",
                        title="d1",
                        message="m1",
                        created_ts_ms=ts1,
                        read=False,
                    )
                )
                db.add(
                    Alert(
                        owner_id=user_id,
                        event_id=None,
                        level="warning",
                        title="d2",
                        message="m2",
                        created_ts_ms=ts2,
                        read=False,
                    )
                )
                db.add(
                    ControlCommand(
                        owner_id=user_id,
                        command_id=f"cmd-{uuid.uuid4().hex[:8]}",
                        device_id=device_id,
                        command="turn_on",
                        params={},
                        status="success",
                        message="ok",
                        issued_ts_ms=ts1,
                        acked_ts_ms=ts1,
                    )
                )
                db.add(
                    ControlCommand(
                        owner_id=user_id,
                        command_id=f"cmd-{uuid.uuid4().hex[:8]}",
                        device_id=device_id,
                        command="turn_off",
                        params={},
                        status="success",
                        message="ok",
                        issued_ts_ms=ts2,
                        acked_ts_ms=ts2,
                    )
                )
                db.commit()
            alerts_d1 = client.get("/api/alerts", params={"date": "2026-05-01"}, headers=headers)
            assert alerts_d1.status_code == 200
            assert [a["title"] for a in alerts_d1.json()] == ["d1"]
            alerts_d2 = client.get("/api/alerts", params={"date": "2026-05-02"}, headers=headers)
            assert [a["title"] for a in alerts_d2.json()] == ["d2"]
            assert len(client.get("/api/alerts", headers=headers).json()) == 2
            assert client.get("/api/alerts", params={"date": "2026-02-30"}, headers=headers).status_code == 422

            cmds_d1 = client.get(f"/api/devices/{device_id}/commands", params={"date": "2026-05-01"}, headers=headers)
            assert cmds_d1.status_code == 200
            assert [c["command"] for c in cmds_d1.json()] == ["turn_on"]
            cmds_d2 = client.get(f"/api/devices/{device_id}/commands", params={"date": "2026-05-02"}, headers=headers)
            assert [c["command"] for c in cmds_d2.json()] == ["turn_off"]
            assert len(client.get(f"/api/devices/{device_id}/commands", headers=headers).json()) == 2
        finally:
            with SessionLocal() as db:
                db.query(Alert).filter(Alert.owner_id == user_id).delete(synchronize_session=False)
                db.query(ControlCommand).filter(ControlCommand.owner_id == user_id).delete(synchronize_session=False)
                db.query(DeviceAuthorization).filter(DeviceAuthorization.device_id == device_id).delete(
                    synchronize_session=False
                )
                device = db.get(Device, device_id)
                if device is not None:
                    db.delete(device)
                user = db.query(User).filter(User.username == username).first()
                if user is not None:
                    db.delete(user)
                db.commit()
