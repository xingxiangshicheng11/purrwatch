import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sensor_sim as sim


def test_build_payload_contract_fields():
    payload = sim.build_payload("bowls-01", 380.04, 1249.96, 24.56, 52.04, "normal")
    assert payload == {
        "node_id": "bowls-01",
        "ts_ms": payload["ts_ms"],
        "food_g": 380.0,
        "water_g": 1250.0,
        "temp_c": 24.6,
        "humidity": 52.0,
        "sampling_mode": "normal",
    }
    assert isinstance(payload["ts_ms"], int)


def test_build_payload_smoke_fields_optional():
    normal = sim.build_payload("bowls-01", 380.0, 1250.0, 24.5, 52.0, "normal")
    assert "smoke_mv" not in normal
    assert "smoke_alarm" not in normal

    smoke = sim.build_payload(
        "smoke-01",
        0.0,
        0.0,
        24.5,
        52.0,
        "normal",
        smoke_mv=1800.04,
        smoke_alarm=True,
    )
    assert smoke["smoke_mv"] == 1800.0
    assert smoke["smoke_alarm"] is True

    smoke_only = sim.build_payload(
        "smoke-01",
        0.0,
        0.0,
        24.5,
        52.0,
        "normal",
        smoke_mv=86.0,
        smoke_alarm=False,
        smoke_only=True,
    )
    assert set(smoke_only) == {"node_id", "ts_ms", "sampling_mode", "smoke_mv", "smoke_alarm"}


def test_build_payload_weights_only_omits_environment_fields():
    payload = sim.build_payload(
        "bowls-01",
        380.04,
        1249.96,
        24.56,
        52.04,
        "normal",
        weights_only=True,
    )
    assert payload == {
        "node_id": "bowls-01",
        "ts_ms": payload["ts_ms"],
        "food_g": 380.0,
        "water_g": 1250.0,
        "sampling_mode": "normal",
    }
    assert isinstance(payload["ts_ms"], int)


def test_build_status_payload():
    online = sim.build_status_payload("bowls-01", True)
    offline = sim.build_status_payload("bowls-01", False)
    assert online["node_id"] == "bowls-01"
    assert online["online"] is True
    assert offline["online"] is False
    assert isinstance(offline["ts_ms"], int)


def test_topics_for_contract():
    assert sim.topics_for("pet", "bowls-01") == {
        "telemetry": "pet/sensor/bowls-01/telemetry",
        "status": "pet/sensor/bowls-01/status",
        "sampling_cmd": "pet/sensor/bowls-01/cmd/sampling",
        "weight_cmd": "pet/sensor/bowls-01/cmd/weight",
    }


def test_parse_weight_command():
    assert sim.parse_weight_command('{"delta_food_g":15}') == (15.0, 0.0)
    assert sim.parse_weight_command(b'{"delta_food_g":5,"delta_water_g":10}') == (5.0, 10.0)


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        '{"delta_food_g":-1}',
        '{"delta_food_g":true}',
        '{"delta_food_g":"15"}',
        '{"delta_food_g":0}',
        b"\xff\xfe",
    ],
)
def test_parse_weight_command_rejects_invalid(raw):
    with pytest.raises(ValueError):
        sim.parse_weight_command(raw)


def test_telemetry_apply_weight_delta():
    state = sim.TelemetryState(food_g=80.0, water_g=1250.0)
    state.apply_delta(food_delta_g=15.0)
    assert state.food_g == 95.0
    assert state.water_g == 1250.0
    state.apply_delta(food_delta_g=-100.0)
    assert state.food_g == 0.0


def test_parse_focus_command_and_clamp():
    assert sim.parse_sampling_command('{"mode":"focus","duration_s":15}') == ("focus", 15.0)
    assert sim.parse_sampling_command(b'{"mode":"focus","duration_s":999}', max_duration_s=300) == ("focus", 300.0)


def test_parse_normal_command_ignores_duration():
    assert sim.parse_sampling_command('{"mode":"normal"}') == ("normal", 0.0)
    assert sim.parse_sampling_command('{"mode":"normal","duration_s":10}') == ("normal", 0.0)


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        "[]",
        '{"mode":"unknown"}',
        '{"mode":"focus"}',
        '{"mode":"focus","duration_s":0}',
        '{"mode":"focus","duration_s":-1}',
        '{"mode":"focus","duration_s":true}',
        '{"mode":"focus","duration_s":"10"}',
        '{"mode":"focus","duration_s":NaN}',
        b"\xff\xfe",
    ],
)
def test_parse_rejects_invalid_commands(raw):
    with pytest.raises(ValueError):
        sim.parse_sampling_command(raw)


def test_sampling_starts_normal():
    controller = sim.SamplingController(normal_interval=1.0, focus_interval=0.2, clock=lambda: 100.0)
    snap = controller.snapshot()
    assert (snap.mode, snap.interval) == ("normal", 1.0)


def test_sampling_focus_expires_automatically():
    now = [100.0]
    controller = sim.SamplingController(1.0, 0.2, clock=lambda: now[0])

    controller.apply_command("focus", 2.5)
    snap = controller.snapshot()
    assert (snap.mode, snap.interval) == ("focus", 0.2)

    now[0] = 102.49
    assert controller.snapshot().mode == "focus"

    now[0] = 102.5
    snap = controller.snapshot()
    assert (snap.mode, snap.interval) == ("normal", 1.0)


def test_sampling_focus_can_be_cancelled_and_extended():
    now = [50.0]
    controller = sim.SamplingController(1.0, 0.2, clock=lambda: now[0])

    controller.apply_command("focus", 30.0)
    now[0] = 51.0
    controller.apply_command("focus", 5.0)
    assert controller.snapshot(now=55.9).mode == "focus"
    assert controller.snapshot(now=56.0).mode == "normal"

    controller.apply_command("focus", 30.0, now=60.0)
    controller.apply_command("normal", now=61.0)
    snap = controller.snapshot(now=61.0)
    assert (snap.mode, snap.interval) == ("normal", 1.0)


def test_invalid_sampling_interval_rejected():
    with pytest.raises(ValueError):
        sim.SamplingController(0, 0.2)
    with pytest.raises(ValueError):
        sim.SamplingController(1.0, 0)


def test_sampling_cadence_matches_cli_dry_output():
    payload = sim.build_payload("bowls-01", 380.0, 1250.0, 24.5, 52.0, "normal")
    assert payload["food_g"] == 380.0
    assert payload["water_g"] == 1250.0

    state = sim.TelemetryState()
    state.advance(1.0)
    assert state.food_g == pytest.approx(378.5)
    assert state.water_g == pytest.approx(1248.0)
    assert state.temp_c == pytest.approx(24.6)
    assert state.humidity == pytest.approx(52.2)


def test_telemetry_drift_is_time_based_not_publish_rate_based():
    normal_state = sim.TelemetryState()
    normal_state.advance(1.0)

    focus_state = sim.TelemetryState()
    for _ in range(5):
        focus_state.advance(0.2)

    assert focus_state.food_g == pytest.approx(normal_state.food_g)
    assert focus_state.water_g == pytest.approx(normal_state.water_g)
    assert focus_state.temp_c == pytest.approx(normal_state.temp_c)
    assert focus_state.humidity == pytest.approx(normal_state.humidity)


def test_telemetry_does_not_go_negative():
    state = sim.TelemetryState(food_g=1.0, water_g=1.0)
    state.advance(10.0)
    assert state.food_g == 0.0
    assert state.water_g == 0.0
