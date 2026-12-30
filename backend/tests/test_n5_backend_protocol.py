import time
import uuid

import pytest

from app import mqtt_client
from app.database import SessionLocal, init_db
from app.models import Alert, SensorNode, SensorReading, User
from app.services import ingest
from app.services.monitor import check_offline_sensor_nodes
from tests.helpers import demo_user_id


@pytest.fixture(scope="module", autouse=True)
def ensure_database():
    init_db()


def _unique(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _create_user_node(node_id: str):
    now = int(time.time() * 1000)
    username = _unique("n5-owner")
    with SessionLocal() as db:
        user = User(username=username, password_hash="test", role="user", created_ts_ms=now)
        db.add(user)
        db.flush()
        owner_id = user.id
        db.add(
            SensorNode(
                node_id=node_id,
                owner_id=owner_id,
                name="N5 协议测试节点",
                location="测试环境",
                online=False,
                last_seen_ts_ms=None,
                sampling_mode="normal",
                updated_ts_ms=now,
            )
        )
        db.commit()
    return owner_id


def _create_demo_node(node_id: str):
    now = int(time.time() * 1000)
    with SessionLocal() as db:
        db.add(
            SensorNode(
                node_id=node_id,
                owner_id=demo_user_id(),
                name="N5 协议测试节点",
                location="测试环境",
                online=False,
                last_seen_ts_ms=None,
                sampling_mode="normal",
                updated_ts_ms=now,
            )
        )
        db.commit()


def _cleanup_node(node_id: str):
    with SessionLocal() as db:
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


def test_mqtt_dispatch_three_n5_nodes_are_owner_scoped_and_field_isolated():
    env_node = _unique("env-01-test")
    pir_node = _unique("pir-01-test")
    smoke_node = _unique("smoke-01-test")
    demo_id = demo_user_id()
    # 固定在北京时间白天窗口内，避免随机落到 22:00–07:00 触发 PIR 夜间热源告警
    base = 1_701_734_400_000 + (uuid.uuid4().int % 21_600_000)
    nodes = (env_node, pir_node, smoke_node)
    try:
        for node_id in nodes:
            _create_demo_node(node_id)

        mqtt_client._dispatch(
            f"pet/sensor/{env_node}/telemetry",
            {
                "node_id": env_node,
                "ts_ms": base,
                "temp_c": 24.5,
                "humidity": 50.0,
                "illuminance": 320.0,
                "food_g": None,
                "water_g": None,
                "sampling_mode": "normal",
            },
        )
        mqtt_client._dispatch(
            f"pet/sensor/{pir_node}/telemetry",
            {
                "node_id": pir_node,
                "ts_ms": base,
                "pir_motion": True,
                "food_g": None,
                "water_g": None,
                "sampling_mode": "normal",
            },
        )
        mqtt_client._dispatch(
            f"pet/sensor/{smoke_node}/telemetry",
            {
                "node_id": smoke_node,
                "ts_ms": base,
                "smoke_mv": 70,
                "food_g": None,
                "water_g": None,
                "sampling_mode": "normal",
            },
        )

        with SessionLocal() as db:
            env_row = db.query(SensorReading).filter(SensorReading.node_id == env_node).one()
            pir_row = db.query(SensorReading).filter(SensorReading.node_id == pir_node).one()
            smoke_row = db.query(SensorReading).filter(SensorReading.node_id == smoke_node).one()
            for row in (env_row, pir_row, smoke_row):
                assert row.owner_id == demo_id
                assert row.ts_ms == base
                assert row.food_g is None and row.water_g is None
            assert (env_row.temp_c, env_row.humidity, env_row.illuminance) == (24.5, 50.0, 320.0)
            assert env_row.pir_motion is None and env_row.smoke_mv is None and env_row.smoke_alarm is None
            assert pir_row.pir_motion is True
            assert pir_row.temp_c is None and pir_row.smoke_mv is None and pir_row.smoke_alarm is None
            assert smoke_row.smoke_mv == 70.0
            assert smoke_row.smoke_alarm is None and smoke_row.pir_motion is None
            assert smoke_row.temp_c is None
            for node_id in nodes:
                node = db.get(SensorNode, node_id)
                assert node.online is True
                assert node.last_seen_ts_ms == base
            assert db.query(Alert).filter(Alert.message.like(f"%{env_node}%")).count() == 0
            assert db.query(Alert).filter(Alert.message.like(f"%{pir_node}%")).count() == 0
            assert db.query(Alert).filter(Alert.message.like(f"%{smoke_node}%")).count() == 0
    finally:
        for node_id in nodes:
            _cleanup_node(node_id)


def test_mqtt_dispatch_ignores_unknown_node_and_invalid_payload_fields():
    known_node = _unique("env-01-test")
    unknown_node = _unique("unknown-01-test")
    base = 1_700_710_000_000 + (uuid.uuid4().int % 100_000_000)
    try:
        _create_demo_node(known_node)
        mqtt_client._dispatch(
            f"pet/sensor/{unknown_node}/telemetry",
            {"node_id": unknown_node, "ts_ms": base, "temp_c": 25.0},
        )
        with SessionLocal() as db:
            assert db.query(SensorReading).filter(SensorReading.node_id == unknown_node).count() == 0

        mqtt_client._dispatch(
            f"pet/sensor/{known_node}/telemetry",
            {
                "node_id": known_node,
                "ts_ms": base,
                "temp_c": 25.0,
                "humidity": 50.0,
                "illuminance": 300.0,
                "pir_motion": "invalid",
                "smoke_mv": "not-a-number",
                "smoke_alarm": "yes",
                "food_g": None,
                "water_g": None,
            },
        )
        with SessionLocal() as db:
            row = db.query(SensorReading).filter(SensorReading.node_id == known_node).one()
            assert row.temp_c == 25.0
            assert row.pir_motion is None
            assert row.smoke_mv is None
            assert row.smoke_alarm is None
            assert row.food_g is None and row.water_g is None
    finally:
        _cleanup_node(known_node)


def test_missing_ts_ms_falls_back_to_server_time(monkeypatch):
    node_id = _unique("smoke-01-test")
    base = 1_700_720_000_000 + (uuid.uuid4().int % 100_000_000)
    fixed_now = 1_900_000_000_000
    try:
        _create_demo_node(node_id)
        monkeypatch.setattr(ingest, "_now_ms", lambda: fixed_now)
        with SessionLocal() as db:
            reading = ingest.ingest_telemetry(
                db,
                {
                    "node_id": node_id,
                    "smoke_mv": 70,
                    "food_g": None,
                    "water_g": None,
                    "sampling_mode": "normal",
                },
            )
            assert reading is not None
            assert reading.ts_ms == fixed_now
            assert reading.smoke_mv == 70.0
            node = db.get(SensorNode, node_id)
            assert node.last_seen_ts_ms == fixed_now
            assert node.updated_ts_ms == fixed_now
            # Explicit timestamp remains authoritative when provided.
            explicit = ingest.ingest_telemetry(
                db,
                {"node_id": node_id, "ts_ms": base, "smoke_mv": 71},
            )
            assert explicit is not None
            assert explicit.ts_ms == base
    finally:
        _cleanup_node(node_id)


def test_n5_null_weights_do_not_trigger_weight_alerts():
    node_id = _unique("env-01-test")
    base = 1_700_730_000_000 + (uuid.uuid4().int % 100_000_000)
    try:
        _create_demo_node(node_id)
        with SessionLocal() as db:
            reading = ingest.ingest_telemetry(
                db,
                {
                    "node_id": node_id,
                    "ts_ms": base,
                    "temp_c": 24.0,
                    "humidity": 50.0,
                    "illuminance": 300.0,
                    "food_g": None,
                    "water_g": None,
                },
            )
            assert reading is not None
            assert reading.food_g is None and reading.water_g is None
            alerts = db.query(Alert).filter(Alert.message.like(f"%{node_id}%")).all()
            assert alerts == []
    finally:
        _cleanup_node(node_id)


def test_explicit_low_weights_still_trigger_low_weight_alerts_with_boundary():
    node_id = _unique("weight-test")
    owner_id = None
    base = 1_700_740_000_000 + (uuid.uuid4().int % 100_000_000)
    try:
        owner_id = _create_user_node(node_id)
        with SessionLocal() as db:
            at_boundary = ingest.ingest_telemetry(
                db, {"node_id": node_id, "ts_ms": base, "food_g": 80.0, "water_g": 150.0}
            )
            assert at_boundary is not None
            assert db.query(Alert).filter(Alert.owner_id == owner_id, Alert.title == "食盆重量偏低").count() == 0
            assert db.query(Alert).filter(Alert.owner_id == owner_id, Alert.title == "水盆重量偏低").count() == 0

            below = ingest.ingest_telemetry(
                db, {"node_id": node_id, "ts_ms": base + 1000, "food_g": 79.9, "water_g": 149.9}
            )
            assert below is not None
            assert db.query(Alert).filter(Alert.owner_id == owner_id, Alert.title == "食盆重量偏低").count() == 1
            assert db.query(Alert).filter(Alert.owner_id == owner_id, Alert.title == "水盆重量偏低").count() == 1
    finally:
        if owner_id is not None:
            _cleanup_user(owner_id)


def test_smoke_mv_boundary_and_raw_adc_no_unverified_smoke_alarm():
    node_id = _unique("smoke-01-test")
    owner_id = None
    base = 1_700_750_000_000 + (uuid.uuid4().int % 100_000_000)
    try:
        owner_id = _create_user_node(node_id)
        with SessionLocal() as db:
            low = ingest.ingest_telemetry(db, {"node_id": node_id, "ts_ms": base, "smoke_mv": 70})
            assert low is not None
            assert low.smoke_mv == 70.0
            assert low.smoke_alarm is None
            assert db.query(Alert).filter(Alert.owner_id == owner_id, Alert.title == "烟雾异常").count() == 0

            just_below = ingest.ingest_telemetry(db, {"node_id": node_id, "ts_ms": base + 1000, "smoke_mv": 1499.9})
            assert just_below is not None
            assert db.query(Alert).filter(Alert.owner_id == owner_id, Alert.title == "烟雾异常").count() == 0

            at_threshold = ingest.ingest_telemetry(db, {"node_id": node_id, "ts_ms": base + 2000, "smoke_mv": 1500.0})
            assert at_threshold is not None
            alerts = db.query(Alert).filter(Alert.owner_id == owner_id, Alert.title == "烟雾异常").all()
            assert len(alerts) == 1
            assert alerts[0].level == "critical"
            assert "1500.0" in (alerts[0].message or "")
    finally:
        if owner_id is not None:
            _cleanup_user(owner_id)


def test_status_offline_alert_and_recovery_update_node_state():
    node_id = _unique("pir-01-test")
    owner_id = None
    base = 1_700_760_000_000 + (uuid.uuid4().int % 100_000_000)
    try:
        owner_id = _create_user_node(node_id)
        with SessionLocal() as db:
            online = ingest.ingest_sensor_status(db, {"node_id": node_id, "ts_ms": base, "online": True})
            assert online is not None and online.online is True
            alerts = check_offline_sensor_nodes(db, base + 31_000, threshold_s=30)
            assert any(node_id in (alert.message or "") for alert in alerts)
            node = db.get(SensorNode, node_id)
            assert node.online is False

            recovered = ingest.ingest_sensor_status(db, {"node_id": node_id, "ts_ms": base + 32_000, "online": True})
            assert recovered is not None
            assert recovered.online is True
            assert recovered.last_seen_ts_ms == base + 32_000

            reading = ingest.ingest_telemetry(db, {"node_id": node_id, "ts_ms": base + 33_000, "pir_motion": False})
            assert reading is not None
            node = db.get(SensorNode, node_id)
            assert node.online is True
            assert node.last_seen_ts_ms == base + 33_000
    finally:
        if owner_id is not None:
            _cleanup_user(owner_id)
