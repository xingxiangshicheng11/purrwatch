from typing import Any, Optional


def apply_device_command(
    device_type: str,
    state: Optional[dict[str, Any]],
    command: str,
    params: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    new_state = dict(state or {})
    params = params or {}
    if command in {"turn_on", "on", "start"}:
        new_state["power"] = "on"
    elif command in {"turn_off", "off", "stop"}:
        new_state["power"] = "off"
    elif command in {"set_temperature", "set_temp"}:
        if "target_temp_c" in params:
            new_state["target_temp_c"] = params["target_temp_c"]
    elif command == "feed" and device_type == "pet_feeder":
        portions = params.get("portions", 1)
        new_state["last_feed_portions"] = portions
    elif command in {"toggle"}:
        new_state["power"] = "off" if new_state.get("power") == "on" else "on"
    else:
        new_state["last_command"] = command
    return new_state
