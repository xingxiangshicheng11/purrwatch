import argparse
import json
import time


DEVICES = [
    {"device_id": "ac_living", "device_type": "ac", "state": {"power": "off", "target_temp_c": 26}},
    {"device_id": "fan_living", "device_type": "fan", "state": {"power": "off"}},
]


def build_state_payload(device: dict) -> dict:
    return {
        "device_id": device["device_id"],
        "ts_ms": int(time.time() * 1000),
        "online": True,
        "state": device["state"],
    }


def build_command_payload(device_id: str, command: str, params: dict | None = None) -> dict:
    return {
        "command_id": f"cmd-sim-{int(time.time() * 1000)}",
        "ts_ms": int(time.time() * 1000),
        "command": command,
        "params": params or {},
    }


def build_ack_payload(command_id: str, status: str = "success", message: str = "ok") -> dict:
    return {
        "command_id": command_id,
        "ts_ms": int(time.time() * 1000),
        "status": status,
        "message": message,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="PurrWatch virtual smart devices simulator")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--device-id", default="ac_living")
    parser.add_argument("--command", default="turn_on")
    args = parser.parse_args()

    payloads = [build_state_payload(device) for device in DEVICES]
    command = build_command_payload(args.device_id, args.command, {"target_temp_c": 26})
    payloads.append(command)
    payloads.append(build_ack_payload(command["command_id"]))

    for payload in payloads:
        print(json.dumps(payload, ensure_ascii=False))


if __name__ == "__main__":
    main()
