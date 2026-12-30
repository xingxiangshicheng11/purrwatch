import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import virtual_devices as vd


def test_topics_for_matches_contract():
    topics = vd.topics_for("pet", "ac_living")
    assert topics["state"] == "pet/device/ac_living/state"
    assert topics["command"] == "pet/device/ac_living/command"
    assert topics["ack"] == "pet/device/ac_living/ack"


def test_state_payload_shape():
    payload = vd.build_state_payload("ac_living", {"power": "off", "target_temp_c": 26}, online=True)
    assert payload["device_id"] == "ac_living"
    assert payload["online"] is True
    assert payload["state"] == {"power": "off", "target_temp_c": 26}
    assert isinstance(payload["ts_ms"], int)


def test_ack_payload_shape():
    payload = vd.build_ack_payload("cmd-1", "failed", "boom")
    assert payload == {
        "command_id": "cmd-1",
        "ts_ms": payload["ts_ms"],
        "status": "failed",
        "message": "boom",
    }


@pytest.mark.parametrize(
    "command,params,expected",
    [
        ("turn_on", {}, "on"),
        ("turn_off", {}, "off"),
        ("on", {}, "on"),
        ("start", {}, "on"),
    ],
)
def test_apply_command_power_aliases(command, params, expected):
    state = vd.apply_command("ac", {"power": "off"}, command, params)
    assert state["power"] == expected


def test_apply_command_turn_on_with_target_temperature_for_ac():
    state = vd.apply_command("ac", {"power": "off", "target_temp_c": 26}, "turn_on", {"target_temp_c": 23})
    assert state == {"power": "on", "target_temp_c": 23}
    fan = vd.apply_command("fan", {"power": "off"}, "turn_on", {"target_temp_c": 23})
    assert fan == {"power": "on"}


def test_apply_command_set_temperature_only_touches_temp():
    state = vd.apply_command("ac", {"power": "off", "target_temp_c": 26}, "set_temperature", {"target_temp_c": 24})
    assert state == {"power": "off", "target_temp_c": 24}


def test_apply_command_set_temperature_without_param_is_noop():
    state = vd.apply_command("ac", {"power": "off", "target_temp_c": 26}, "set_temperature", {})
    assert state == {"power": "off", "target_temp_c": 26}


def test_apply_command_feed_only_for_feeder():
    feeder = vd.apply_command("pet_feeder", {"power": "on", "last_feed_portions": 0}, "feed", {"portions": 2})
    assert feeder["last_feed_portions"] == 2

    other = vd.apply_command("fan", {"power": "off"}, "feed", {"portions": 2})
    assert other == {"power": "off", "last_command": "feed"}


def test_apply_command_toggle():
    assert vd.apply_command("fan", {"power": "off"}, "toggle", {})["power"] == "on"
    assert vd.apply_command("fan", {"power": "on"}, "toggle", {})["power"] == "off"


def test_apply_command_unknown_records_last_command():
    state = vd.apply_command("fan", {"power": "off"}, "panic", {})
    assert state == {"power": "off", "last_command": "panic"}


def test_parse_command_ok():
    raw = json.dumps({"command_id": "cmd-1", "ts_ms": 1, "command": "turn_on", "params": {"target_temp_c": 24}})
    assert vd.parse_command(raw) == ("cmd-1", "turn_on", {"target_temp_c": 24})
    # bytes 也要能解析
    assert vd.parse_command(raw.encode("utf-8")) == ("cmd-1", "turn_on", {"target_temp_c": 24})


def test_parse_command_defaults_params_to_empty_dict():
    raw = json.dumps({"command_id": "cmd-1", "command": "turn_off"})
    assert vd.parse_command(raw) == ("cmd-1", "turn_off", {})


@pytest.mark.parametrize(
    "raw,reason",
    [
        ("not json", "not valid JSON"),
        ("[1, 2]", "not a JSON object"),
        (json.dumps({"command": "turn_on"}), "missing command_id"),
        (json.dumps({"command_id": "cmd-1"}), "missing command"),
        (json.dumps({"command_id": "cmd-1", "command": "turn_on", "params": [1]}), "params must be"),
    ],
)
def test_parse_command_rejects_bad_payload(raw, reason):
    with pytest.raises(ValueError) as excinfo:
        vd.parse_command(raw)
    assert reason in str(excinfo.value)


def test_ack_status_and_message():
    status, message = vd._ack_for("pet_feeder", "feed", {"portions": 1}, False, "")
    assert status == "success"
    assert "15 g" in message
    assert vd._ack_for("ac", "turn_on", {}, True, "")[0] == "failed"
    assert vd._ack_for("ac", "turn_on", {}, False, "turn_on") == ("failed", "simulated failure for turn_on")
    assert vd._ack_for("ac", "turn_off", {}, False, "")[0] == "success"


def test_dry_run_returns_zero_and_prints_payloads(capsys):
    assert vd.main(["--dry-run"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    assert len(lines) == len(vd.DEVICE_DEFS) + 2
    assert {item["device_id"] for item in lines if "device_id" in item} == {
        item["device_id"] for item in vd.DEVICE_DEFS
    }


def test_unknown_device_id_returns_two():
    assert vd.main(["--dry-run", "--devices", "nope_01"]) == 2


def test_water_fountain_is_opt_in():
    default_ids = {item["device_id"] for item in vd.DEVICE_DEFS}
    extra_ids = {item["device_id"] for item in vd.EXTRA_DEVICE_DEFS}
    assert "dispenser_01" in extra_ids
    assert "dispenser_01" not in default_ids
