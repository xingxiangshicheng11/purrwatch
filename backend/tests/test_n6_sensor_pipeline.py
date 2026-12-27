import math
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app import mqtt_client
from app.database import SessionLocal, init_db
from app.main import app
from app.models import Alert, SensorNode, SensorReading, User
from app.services import ingest
from app.services.monitor import check_offline_sensor_nodes
from tests.helpers import authenticate_demo, demo_user_id


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        authenticate_demo(test_client)
        yield test_client


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _create_node(node_id: str, owner_id: int | None = None) -> int:
    now = int(time.time() * 1000)
    owner_id = demo_user_id() if owner_id is None else owner_id
    with SessionLocal() as db:
        db.add(
            SensorNode(
                node_id=node_id,
                owner_id=owner_id,
                name="N6 协议验证节点",
                location="测试环境",
                online=False,
                last_seen_ts_ms=None,
                sampling_mode="normal",
                updated_ts_ms=now,
            )
        )
        db.commit()
    return owner_id


def _create_user_node(node_id: str):
    now = int(time.time() * 1000)
    username = _unique("n6-owner")
    with SessionLocal() as db:
        user = User(username=username, password_hash="test", role="user", created_ts_ms=now)
        db.add(user)
        db.flush()
        owner_id = user.id
        db.add(
            SensorNode(
                node_id=node_id,
                owner_id=owner_id,
                name="N6 用户隔离节点",
                location="测试环境",
                online=False,
                last_seen_ts_ms=None,
                sampling_mode="normal",
                updated_ts_ms=now,
            )
        )
        db.commit()
    return owner_id


def _cleanup_nodes(node_ids: list[str]):
    with SessionLocal() as db:
        for node_id in node_ids:
            db.query(Alert).filter(Alert.message.like(f"%{node_id}%")).delete(synchronize_session=False)
            db.query(SensorReading).filter(SensorReading.node_id == node_id).delete(synchronize_session=False)
            node = db.get(SensorNode, node_id)
            if node is not None:
                db.delete(node)
        db.commit()


def _cleanup_user(owner_id: int):
    with SessionLocal() as db:
        db.query(Alert).filter(Alert.owner_id == owner_id).delete(synchronize_session=False)
        db.query(SensorReading).filter(SensorReading.owner_id == owner_id).delete(synchronize_session=False)
        db.query(SensorNode).filter(SensorNode.owner_id == owner_id).delete(synchronize_session=False)
        user = db.get(User, owner_id)
        if user is not None:
            db.delete(user)
        db.commit()


def test_three_board_nodes_ingest_owner_isolation_and_api_queries(client):
    env_node = _unique("env-01-n6")
    pir_node = _unique("pir-01-n6")
    smoke_node = _unique("smoke-01-n6")
    demo_id = demo_user_id()
    base = int(time.time() * 1000) - 5000
    nodes = [env_node, pir_node, smoke_node]
    try:
        for node_id in nodes:
            _create_node(node_id)

        # Three consecutive 1 Hz telemetry messages per board through the real MQTT dispatch path.
        for i in range(3):
            ts = base + i * 1000
            mqtt_client._dispatch(
                f"pet/sensor/{env_node}/telemetry",
                {
                    "node_id": env_node,
                    "ts_ms": ts,
                    "temp_c": 24.5 + i * 0.1,
                    "humidity": 50.0 + i,
                    "illuminance": 300.0 + i,
                    "food_g": None,
                    "water_g": None,
                    "sampling_mode": "normal",
                },
            )
            mqtt_client._dispatch(
                f"pet/sensor/{pir_node}/telemetry",
                {
                    "node_id": pir_node,
                    "ts_ms": ts,
                    "pir_motion": i == 1,
                    "food_g": None,
                    "water_g": None,
                    "sampling_mode": "normal",
                },
            )
            mqtt_client._dispatch(
                f"pet/sensor/{smoke_node}/telemetry",
                {
                    "node_id": smoke_node,
                    "ts_ms": ts,
                    "smoke_mv": 61 + i,
                    "food_g": None,
                    "water_g": None,
                    "sampling_mode": "normal",
                },
            )

        with SessionLocal() as db:
            for node_id in nodes:
                rows = (
                    db.query(SensorReading)
                    .filter(SensorReading.node_id == node_id)
                    .order_by(SensorReading.ts_ms.asc())
                    .all()
                )
                assert len(rows) == 3
                assert all(row.owner_id == demo_id for row in rows)
                assert all(row.food_g is None and row.water_g is None for row in rows)
                node = db.get(SensorNode, node_id)
                assert node is not None and node.online is True
                assert node.last_seen_ts_ms == base + 2000

            env_rows = db.query(SensorReading).filter(SensorReading.node_id == env_node).all()
            assert all(row.pir_motion is None and row.smoke_mv is None and row.smoke_alarm is None for row in env_rows)
            assert all(
                row.temp_c is not None and row.humidity is not None and row.illuminance is not None for row in env_rows
            )
            pir_rows = db.query(SensorReading).filter(SensorReading.node_id == pir_node).all()
            assert all(row.pir_motion is not None for row in pir_rows)
            assert all(
                row.temp_c is None
                and row.humidity is None
                and row.illuminance is None
                and row.smoke_mv is None
                and row.smoke_alarm is None
                for row in pir_rows
            )
            smoke_rows = db.query(SensorReading).filter(SensorReading.node_id == smoke_node).all()
            assert all(row.smoke_mv is not None and row.smoke_alarm is None for row in smoke_rows)
            assert all(
                row.temp_c is None and row.humidity is None and row.illuminance is None and row.pir_motion is None
                for row in smoke_rows
            )
            assert db.query(Alert).filter(Alert.message.like(f"%{smoke_node}%")).count() == 0

        listed = client.get("/api/sensor-nodes")
        assert listed.status_code == 200
        by_id = {item["node_id"]: item for item in listed.json()}
        for node_id in nodes:
            assert node_id in by_id
            assert by_id[node_id]["online"] is True
            assert by_id[node_id]["last_seen_ts_ms"] == base + 2000

        latest_checks = [
            (env_node, "temp_c", 24.7, ("humidity", "illuminance")),
            (pir_node, "pir_motion", False, ()),
            (smoke_node, "smoke_mv", 63.0, ()),
        ]
        for node_id, field, expected, extra_fields in latest_checks:
            response = client.get("/api/telemetry/latest", params={"node_id": node_id})
            assert response.status_code == 200
            body = response.json()
            assert body["node_id"] == node_id
            assert body["ts_ms"] == base + 2000
            assert body[field] == expected
            for extra in extra_fields:
                assert body[extra] is not None
            assert body["food_g"] is None and body["water_g"] is None
            assert body["smoke_alarm"] is None
            if node_id == pir_node:
                assert body["temp_c"] is None and body["smoke_mv"] is None
            if node_id == smoke_node:
                assert body["temp_c"] is None and body["pir_motion"] is None

        for node_id in nodes:
            response = client.get("/api/telemetry/series", params={"node_id": node_id, "hours": 24})
            assert response.status_code == 200
            rows = response.json()
            assert len(rows) == 3
            assert all(row["node_id"] == node_id for row in rows)
            assert [row["ts_ms"] for row in rows] == [base, base + 1000, base + 2000]
            assert all(row["food_g"] is None and row["water_g"] is None for row in rows)

        assert client.get("/api/telemetry/series", params={"node_id": env_node, "hours": 0}).status_code == 422
        assert client.get("/api/telemetry/series", params={"node_id": env_node, "hours": 721}).status_code == 422
        assert client.get("/api/telemetry/latest", params={"node_id": _unique("unknown-n6")}).status_code == 404

        # A user with no ownership cannot list or query the demo-owned node readings.
        other_username = _unique("n6-other")
        registered = client.post(
            "/api/auth/register",
            json={"username": other_username, "password": "test-pass-123"},
        )
        assert registered.status_code == 201
        other_token = registered.json()["access_token"]
        other_headers = {"Authorization": f"Bearer {other_token}"}
        other_nodes = client.get("/api/sensor-nodes", headers=other_headers)
        assert other_nodes.status_code == 200
        assert node_ids_disjoint(other_nodes.json(), nodes)
        assert (
            client.get("/api/telemetry/latest", params={"node_id": env_node}, headers=other_headers).status_code == 404
        )
        other_series = client.get(
            "/api/telemetry/series", params={"node_id": env_node, "hours": 24}, headers=other_headers
        )
        assert other_series.status_code == 200 and other_series.json() == []
        with SessionLocal() as db:
            user = db.query(User).filter(User.username == other_username).one()
            db.query(Alert).filter(Alert.owner_id == user.id).delete(synchronize_session=False)
            db.query(SensorReading).filter(SensorReading.owner_id == user.id).delete(synchronize_session=False)
            db.query(SensorNode).filter(SensorNode.owner_id == user.id).delete(synchronize_session=False)
            db.delete(user)
            db.commit()
    finally:
        _cleanup_nodes(nodes)


def node_ids_disjoint(items: list[dict], expected: list[str]) -> bool:
    returned_ids = {item["node_id"] for item in items}
    return not any(node_id in returned_ids for node_id in expected)


def test_topic_payload_mismatch_and_missing_node_id_are_rejected(client):
    env_node = _unique("env-01-n6")
    pir_node = _unique("pir-01-n6")
    smoke_node = _unique("smoke-01-n6")
    base = 1_700_000_000_000 + (uuid.uuid4().int % 100_000_000)
    nodes = [env_node, pir_node, smoke_node]
    try:
        for node_id in nodes:
            _create_node(node_id)
        with SessionLocal() as db:
            bowls_before = db.query(SensorReading).filter(SensorReading.node_id == "bowls-01").count()

        # Topic says env-01 but payload claims pir-01: reject and leave both nodes untouched.
        mqtt_client._dispatch(
            f"pet/sensor/{env_node}/telemetry",
            {"node_id": pir_node, "ts_ms": base, "pir_motion": True, "temp_c": 25.0},
        )
        mqtt_client._dispatch(
            f"pet/sensor/{env_node}/status",
            {"node_id": pir_node, "ts_ms": base, "online": True},
        )
        # Missing/wrong node_id must not fall back to bowls-01 or any other node.
        mqtt_client._dispatch(f"pet/sensor/{env_node}/telemetry", {"ts_ms": base, "temp_c": 25.0})
        mqtt_client._dispatch(f"pet/sensor/{env_node}/telemetry", {"node_id": None, "ts_ms": base, "smoke_mv": 70})
        mqtt_client._dispatch(f"pet/sensor/{env_node}/telemetry", {"node_id": 123, "ts_ms": base, "smoke_mv": 70})
        mqtt_client._dispatch(
            f"pet/sensor/{env_node}/telemetry",
            {"node_id": smoke_node, "ts_ms": base, "smoke_mv": 70, "smoke_alarm": True},
        )

        with SessionLocal() as db:
            for node_id in nodes:
                assert db.query(SensorReading).filter(SensorReading.node_id == node_id).count() == 0
                node = db.get(SensorNode, node_id)
                assert node is not None and node.online is False and node.last_seen_ts_ms is None
            assert db.query(SensorReading).filter(SensorReading.node_id == "bowls-01").count() == bowls_before

        # Direct ingest paths apply the same missing-node guard.
        with SessionLocal() as db:
            assert ingest.ingest_telemetry(db, {"ts_ms": base, "temp_c": 25.0}) is None
            assert ingest.ingest_sensor_status(db, {"ts_ms": base, "online": True}) is None

        # A correctly addressed message still succeeds after the rejected messages.
        mqtt_client._dispatch(
            f"pet/sensor/{env_node}/telemetry",
            {"node_id": env_node, "ts_ms": base + 1, "temp_c": 25.0, "food_g": None, "water_g": None},
        )
        with SessionLocal() as db:
            assert db.query(SensorReading).filter(SensorReading.node_id == env_node).count() == 1
            node = db.get(SensorNode, env_node)
            assert node is not None and node.online is True and node.last_seen_ts_ms == base + 1
    finally:
        _cleanup_nodes(nodes)


def test_cross_board_fields_are_ignored_for_three_board_prefixes():
    env_node = _unique("env-01-n6")
    pir_node = _unique("pir-01-n6")
    smoke_node = _unique("smoke-01-n6")
    base = int(time.time() * 1000) - 2000
    nodes = [env_node, pir_node, smoke_node]
    try:
        for node_id in nodes:
            _create_node(node_id)

        mqtt_client._dispatch(
            f"pet/sensor/{env_node}/telemetry",
            {
                "node_id": env_node,
                "ts_ms": base,
                "temp_c": 25.0,
                "humidity": 50.0,
                "illuminance": 300.0,
                "pir_motion": True,
                "smoke_mv": 1800.0,
                "smoke_alarm": True,
                "food_g": 12.0,
                "water_g": 34.0,
            },
        )
        mqtt_client._dispatch(
            f"pet/sensor/{pir_node}/telemetry",
            {
                "node_id": pir_node,
                "ts_ms": base,
                "pir_motion": True,
                "temp_c": 26.0,
                "smoke_mv": 1801.0,
                "smoke_alarm": True,
                "food_g": 12.0,
                "water_g": 34.0,
            },
        )
        mqtt_client._dispatch(
            f"pet/sensor/{smoke_node}/telemetry",
            {
                "node_id": smoke_node,
                "ts_ms": base,
                "smoke_mv": 80.0,
                "temp_c": 27.0,
                "illuminance": 999.0,
                "pir_motion": True,
                "food_g": 12.0,
                "water_g": 34.0,
            },
        )

        with SessionLocal() as db:
            env_row = db.query(SensorReading).filter(SensorReading.node_id == env_node).one()
            assert (env_row.temp_c, env_row.humidity, env_row.illuminance) == (25.0, 50.0, 300.0)
            assert env_row.pir_motion is None and env_row.smoke_mv is None and env_row.smoke_alarm is None
            assert env_row.food_g is None and env_row.water_g is None

            pir_row = db.query(SensorReading).filter(SensorReading.node_id == pir_node).one()
            assert pir_row.pir_motion is True
            assert pir_row.temp_c is None and pir_row.smoke_mv is None and pir_row.smoke_alarm is None
            assert pir_row.food_g is None and pir_row.water_g is None

            smoke_row = db.query(SensorReading).filter(SensorReading.node_id == smoke_node).one()
            assert smoke_row.smoke_mv == 80.0 and smoke_row.smoke_alarm is None
            assert smoke_row.temp_c is None and smoke_row.illuminance is None and smoke_row.pir_motion is None
            assert smoke_row.food_g is None and smoke_row.water_g is None

            for node_id in nodes:
                assert db.query(Alert).filter(Alert.message.like(f"%{node_id}%")).count() == 0
    finally:
        _cleanup_nodes(nodes)


def test_duplicate_and_out_of_order_telemetry():
    node_id = _unique("env-01-n6")
    base = 1_700_100_000_000 + (uuid.uuid4().int % 100_000_000)
    try:
        _create_node(node_id)
        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/telemetry",
            {"node_id": node_id, "ts_ms": base + 2000, "temp_c": 25.0, "food_g": None, "water_g": None},
        )
        with SessionLocal() as db:
            first = db.query(SensorReading).filter(SensorReading.node_id == node_id).one()
            first_id = first.id

        # Same node_id + ts_ms is idempotent and does not overwrite/duplicate the reading.
        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/telemetry",
            {"node_id": node_id, "ts_ms": base + 2000, "temp_c": 99.0, "food_g": None, "water_g": None},
        )
        with SessionLocal() as db:
            rows = db.query(SensorReading).filter(SensorReading.node_id == node_id).all()
            assert len(rows) == 1 and rows[0].id == first_id and rows[0].temp_c == 25.0
            node = db.get(SensorNode, node_id)
            assert node is not None and node.last_seen_ts_ms == base + 2000

        # Older telemetry is stored in history but must not replace latest or regress last_seen.
        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/telemetry",
            {"node_id": node_id, "ts_ms": base + 1000, "temp_c": 20.0, "food_g": None, "water_g": None},
        )
        with SessionLocal() as db:
            rows = (
                db.query(SensorReading)
                .filter(SensorReading.node_id == node_id)
                .order_by(SensorReading.ts_ms.asc())
                .all()
            )
            assert [(row.ts_ms, row.temp_c) for row in rows] == [(base + 1000, 20.0), (base + 2000, 25.0)]
            node = db.get(SensorNode, node_id)
            assert node is not None and node.online is True
            assert node.last_seen_ts_ms == base + 2000
            latest = (
                db.query(SensorReading)
                .filter(SensorReading.node_id == node_id)
                .order_by(SensorReading.ts_ms.desc())
                .first()
            )
            assert latest is not None and latest.ts_ms == base + 2000 and latest.temp_c == 25.0
    finally:
        _cleanup_nodes([node_id])


def test_status_offline_recovery_and_monotonic_last_seen():
    node_id = _unique("pir-01-n6")
    base = 1_700_200_000_000 + (uuid.uuid4().int % 100_000_000)
    try:
        _create_node(node_id)
        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/status", {"node_id": node_id, "ts_ms": base + 10000, "online": True}
        )
        # Older online status must not move last_seen backwards.
        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/status", {"node_id": node_id, "ts_ms": base + 1000, "online": True}
        )
        with SessionLocal() as db:
            node = db.get(SensorNode, node_id)
            assert node is not None and node.online is True and node.last_seen_ts_ms == base + 10000

        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/telemetry", {"node_id": node_id, "ts_ms": base + 20000, "pir_motion": False}
        )
        with SessionLocal() as db:
            node = db.get(SensorNode, node_id)
            assert node is not None and node.online is True and node.last_seen_ts_ms == base + 20000

        # Controlled backend status/LWT-style offline payload (not a BearPi hardware LWT test).
        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/status", {"node_id": node_id, "ts_ms": base + 21000, "online": False}
        )
        with SessionLocal() as db:
            node = db.get(SensorNode, node_id)
            assert node is not None and node.online is False and node.last_seen_ts_ms == base + 20000
            alerts = db.query(Alert).filter(Alert.message.like(f"%{node_id}%"), Alert.title == "传感器离线").all()
            assert len(alerts) == 1
        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/status", {"node_id": node_id, "ts_ms": base + 22000, "online": False}
        )
        with SessionLocal() as db:
            alerts = db.query(Alert).filter(Alert.message.like(f"%{node_id}%"), Alert.title == "传感器离线").all()
            assert len(alerts) == 1

        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/status", {"node_id": node_id, "ts_ms": base + 30000, "online": True}
        )
        with SessionLocal() as db:
            node = db.get(SensorNode, node_id)
            assert node is not None and node.online is True and node.last_seen_ts_ms == base + 30000
        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/telemetry", {"node_id": node_id, "ts_ms": base + 31000, "pir_motion": True}
        )
        with SessionLocal() as db:
            node = db.get(SensorNode, node_id)
            assert node is not None and node.online is True and node.last_seen_ts_ms == base + 31000
    finally:
        _cleanup_nodes([node_id])


def test_offline_timeout_and_recovery():
    node_id = _unique("env-01-n6")
    owner_id = None
    base = 1_700_300_000_000 + (uuid.uuid4().int % 100_000_000)
    try:
        owner_id = _create_user_node(node_id)
        with SessionLocal() as db:
            node = db.get(SensorNode, node_id)
            node.online = True
            node.last_seen_ts_ms = base
            db.commit()
            alerts = check_offline_sensor_nodes(db, base + 31_000, threshold_s=30)
            assert any(node_id in (alert.message or "") for alert in alerts)
            node = db.get(SensorNode, node_id)
            assert node is not None and node.online is False
            second = check_offline_sensor_nodes(db, base + 62_000, threshold_s=30)
            assert not any(node_id in (alert.message or "") for alert in second)

            recovered = ingest.ingest_sensor_status(db, {"node_id": node_id, "ts_ms": base + 63_000, "online": True})
            assert recovered is not None and recovered.online is True
            assert recovered.last_seen_ts_ms == base + 63_000
            reading = ingest.ingest_telemetry(
                db, {"node_id": node_id, "ts_ms": base + 64_000, "temp_c": 24.0, "food_g": None, "water_g": None}
            )
            assert reading is not None
            node = db.get(SensorNode, node_id)
            assert node is not None and node.online is True and node.last_seen_ts_ms == base + 64_000
    finally:
        if owner_id is not None:
            _cleanup_user(owner_id)


def test_missing_null_fields_unknown_and_unowned_nodes():
    env_node = _unique("env-01-n6")
    pir_node = _unique("pir-01-n6")
    smoke_node = _unique("smoke-01-n6")
    unowned_node = _unique("unowned-n6")
    base = int(time.time() * 1000) - 3000
    nodes = [env_node, pir_node, smoke_node, unowned_node]
    try:
        _create_node(env_node)
        _create_node(pir_node)
        _create_node(smoke_node)
        with SessionLocal() as db:
            db.add(
                SensorNode(
                    node_id=unowned_node,
                    owner_id=None,
                    online=False,
                    last_seen_ts_ms=None,
                    sampling_mode="normal",
                    updated_ts_ms=base,
                )
            )
            db.commit()

        mqtt_client._dispatch(
            f"pet/sensor/{env_node}/telemetry",
            {"node_id": env_node, "ts_ms": base, "temp_c": None},
        )
        mqtt_client._dispatch(
            f"pet/sensor/{pir_node}/telemetry",
            {"node_id": pir_node, "ts_ms": base},
        )
        mqtt_client._dispatch(
            f"pet/sensor/{smoke_node}/telemetry",
            {"node_id": smoke_node, "ts_ms": base, "smoke_mv": None},
        )
        mqtt_client._dispatch(
            f"pet/sensor/{unowned_node}/telemetry",
            {"node_id": unowned_node, "ts_ms": base, "temp_c": 25.0},
        )
        mqtt_client._dispatch(
            f"pet/sensor/{_unique('missing-n6')}/telemetry",
            {"node_id": unowned_node, "ts_ms": base, "temp_c": 25.0},
        )

        with SessionLocal() as db:
            for node_id in (env_node, pir_node, smoke_node):
                row = db.query(SensorReading).filter(SensorReading.node_id == node_id).one()
                for field in (
                    "temp_c",
                    "humidity",
                    "illuminance",
                    "pir_motion",
                    "smoke_mv",
                    "smoke_alarm",
                    "food_g",
                    "water_g",
                ):
                    assert getattr(row, field) is None
            assert db.query(SensorReading).filter(SensorReading.node_id == unowned_node).count() == 0
    finally:
        _cleanup_nodes(nodes)


def test_timestamp_boundaries_invalid_types_and_invalid_fields(client, monkeypatch):
    node_id = _unique("smoke-01-n6")
    base = 1_700_400_000_000 + (uuid.uuid4().int % 100_000_000)
    now_box = [base + 11]

    def fake_now():
        value = now_box[0]
        now_box[0] += 1
        return value

    try:
        _create_node(node_id)
        monkeypatch.setattr(ingest, "_now_ms", fake_now)

        # Missing, null, 0 and empty-string timestamps use server receive time.
        with SessionLocal() as db:
            first_row = ingest.ingest_telemetry(db, {"node_id": node_id, "smoke_mv": 61})
            assert first_row is not None and first_row.ts_ms == base + 11
        for i, ts_value in enumerate([None, 0, ""], start=1):
            with SessionLocal() as db:
                row = ingest.ingest_telemetry(db, {"node_id": node_id, "ts_ms": ts_value, "smoke_mv": 62 + i})
                assert row is not None
                assert row.ts_ms == base + 11 + i
                assert row.smoke_mv == 62.0 + i

        # Malformed timestamp types are rejected without changing rows or node state.
        with SessionLocal() as db:
            before_rows = db.query(SensorReading).filter(SensorReading.node_id == node_id).count()
            before_ts = (
                db.query(SensorReading)
                .filter(SensorReading.node_id == node_id)
                .order_by(SensorReading.ts_ms.desc())
                .first()
                .ts_ms
            )
            node_before = db.get(SensorNode, node_id)
            before_last_seen = node_before.last_seen_ts_ms
            for bad_ts in ["not-a-number", "12345", -5, True, False, [], {}, math.nan, math.inf]:
                assert ingest.ingest_telemetry(db, {"node_id": node_id, "ts_ms": bad_ts, "smoke_mv": 70}) is None
            assert db.query(SensorReading).filter(SensorReading.node_id == node_id).count() == before_rows
            assert (
                db.query(SensorReading)
                .filter(SensorReading.node_id == node_id)
                .order_by(SensorReading.ts_ms.desc())
                .first()
                .ts_ms
                == before_ts
            )
            assert db.get(SensorNode, node_id).last_seen_ts_ms == before_last_seen

        # Invalid field types degrade to NULL instead of breaking API serialization.
        mqtt_client._dispatch(
            f"pet/sensor/{node_id}/telemetry",
            {
                "node_id": node_id,
                "ts_ms": base + 500,
                "temp_c": "bad-temp",
                "humidity": True,
                "illuminance": math.nan,
                "pir_motion": "yes",
                "smoke_mv": "bad",
                "smoke_alarm": "yes",
                "food_g": "bad",
                "water_g": [],
            },
        )
        latest_response = client.get("/api/telemetry/latest", params={"node_id": node_id})
        assert latest_response.status_code == 200
        latest = latest_response.json()
        assert latest["ts_ms"] == base + 500
        for field in (
            "temp_c",
            "humidity",
            "illuminance",
            "pir_motion",
            "smoke_mv",
            "smoke_alarm",
            "food_g",
            "water_g",
        ):
            assert latest[field] is None

        # Status timestamp validation and online monotonicity.
        future_last_seen = now_box[0] + 1000
        with SessionLocal() as db:
            node = db.get(SensorNode, node_id)
            node.online = True
            node.last_seen_ts_ms = future_last_seen
            db.commit()
        for bad_ts in ["bad", -1, True, False]:
            with SessionLocal() as db:
                assert ingest.ingest_sensor_status(db, {"node_id": node_id, "ts_ms": bad_ts, "online": True}) is None
                assert db.get(SensorNode, node_id).last_seen_ts_ms == future_last_seen
        with SessionLocal() as db:
            row = ingest.ingest_sensor_status(db, {"node_id": node_id, "online": True})
            assert row is not None and row.last_seen_ts_ms == future_last_seen
    finally:
        _cleanup_nodes([node_id])
