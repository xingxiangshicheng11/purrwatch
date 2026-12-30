import math
import time
import uuid
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..config import settings
from ..models import Alert, ControlCommand, Device, DeviceAuthorization, DeviceLimit
from ..ws_manager import manager

FEEDER_GRAMS_PER_PORTION = 15.0
AC_TARGET_TEMP_MIN_C = 16.0
AC_TARGET_TEMP_MAX_C = 30.0


def feed_weight_delta_g(params: Optional[dict[str, Any]] = None) -> float:
    """Convert a feeder ``feed`` command's portions into simulated bowl grams (1 portion = 15 g)."""
    raw = (params or {}).get("portions", 1)
    if isinstance(raw, bool):
        raw = 1
    try:
        portions = float(raw)
    except (TypeError, ValueError):
        portions = 1.0
    if not math.isfinite(portions) or portions <= 0:
        return 0.0
    return round(portions * FEEDER_GRAMS_PER_PORTION, 1)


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
        if device_type == "ac" and "target_temp_c" in params:
            new_state["target_temp_c"] = params["target_temp_c"]
    elif command in {"turn_off", "off", "stop"}:
        new_state["power"] = "off"
    elif command in {"set_temperature", "set_temp"}:
        if "target_temp_c" in params:
            new_state["target_temp_c"] = params["target_temp_c"]
    elif command == "feed" and device_type == "pet_feeder":
        new_state["last_feed_portions"] = params.get("portions", 1)
    elif command in {"dispense_water", "dispense"} and device_type == "water_fountain":
        new_state["last_dispense_ml"] = params.get("amount_ml", 0)
    elif command in {"toggle"}:
        new_state["power"] = "off" if new_state.get("power") == "on" else "on"
    else:
        new_state["last_command"] = command
    return new_state


def current_day_bounds_ms(now_ms: int) -> tuple[int, int]:
    from .time_utils import beijing_day_bounds_ms

    return beijing_day_bounds_ms(now_ms)


def count_device_used_today(db: Session, device_id: str, now_ms: int) -> int:
    start_ms, end_ms = current_day_bounds_ms(now_ms)
    return (
        db.query(ControlCommand)
        .filter(
            ControlCommand.device_id == device_id,
            ControlCommand.status.in_(("success", "pending")),
            ControlCommand.issued_ts_ms >= start_ms,
            ControlCommand.issued_ts_ms < end_ms,
        )
        .count()
    )


def validate_operation_limits(
    db: Session,
    device: Device,
    command: str,
    params: Optional[dict[str, Any]],
    now_ms: int,
) -> tuple[bool, str]:
    limit = db.get(DeviceLimit, device.id)
    params = params or {}

    if device.device_type == "ac" and command in {"turn_on", "on", "start", "set_temperature", "set_temp"}:
        if "target_temp_c" in params:
            raw_temp = params.get("target_temp_c")
            if isinstance(raw_temp, bool):
                return False, "target temperature must be between 16 and 30"
            try:
                target_temp = float(raw_temp)
            except (TypeError, ValueError):
                return False, "target temperature must be between 16 and 30"
            if (
                not math.isfinite(target_temp)
                or target_temp < AC_TARGET_TEMP_MIN_C
                or target_temp > AC_TARGET_TEMP_MAX_C
            ):
                return False, "target temperature must be between 16 and 30"

    if limit is None:
        return True, "ok"

    if limit.daily_operation_limit is not None:
        used = count_device_used_today(db, device.id, now_ms)
        if used >= limit.daily_operation_limit:
            return False, f"daily operation limit exceeded ({limit.daily_operation_limit})"

    if device.device_type == "pet_feeder" and command == "feed" and limit.single_feed_limit is not None:
        try:
            portions = float(params.get("portions", 1))
        except (TypeError, ValueError):
            portions = 1.0
        if portions > limit.single_feed_limit:
            return False, f"single feed limit exceeded ({limit.single_feed_limit})"

    if (
        device.device_type == "water_fountain"
        and command in {"dispense_water", "dispense"}
        and limit.single_feed_limit is not None
    ):
        try:
            amount_ml = float(params.get("amount_ml", 0))
        except (TypeError, ValueError):
            amount_ml = 0.0
        if amount_ml > limit.single_feed_limit:
            return False, f"single water limit exceeded ({limit.single_feed_limit})"

    return True, "ok"


def _mark_manual_override(db: Session, device: Device, now_ms: int) -> None:
    device.manual_override_ts_ms = now_ms
    auth = db.get(DeviceAuthorization, device.id)
    if auth is None:
        db.add(DeviceAuthorization(device_id=device.id, authorized=False, updated_ts_ms=now_ms))
    else:
        auth.authorized = False
        auth.updated_ts_ms = now_ms


def _broadcast_alert(alert: Alert) -> None:
    manager.broadcast_sync(
        {
            "type": "alert",
            "data": {
                "id": alert.id,
                "event_id": alert.event_id,
                "level": alert.level,
                "title": alert.title,
                "message": alert.message,
                "created_ts_ms": alert.created_ts_ms,
            },
        },
        alert.owner_id,
    )


def execute_command(
    db: Session,
    device: Device,
    command: str,
    params: Optional[dict[str, Any]] = None,
    source: str = "manual",
    now_ms: Optional[int] = None,
) -> tuple[ControlCommand, bool, str]:
    now = int(now_ms if now_ms is not None else time.time() * 1000)
    params = params or {}
    owner_id = device.owner_id
    command_id = f"cmd-{uuid.uuid4().hex[:10]}"
    allowed, reason = validate_operation_limits(db, device, command, params, now)
    if not allowed:
        record = ControlCommand(
            owner_id=owner_id,
            command_id=command_id,
            device_id=device.id,
            command=command,
            params={**params, "source": source},
            status="failed",
            message=reason,
            issued_ts_ms=now,
            acked_ts_ms=now,
        )
        db.add(record)
        db.commit()
        db.refresh(record)
        return record, False, reason

    if settings.mqtt_enabled:
        record = ControlCommand(
            owner_id=owner_id,
            command_id=command_id,
            device_id=device.id,
            command=command,
            params={**params, "source": source},
            status="pending",
            message="command published, waiting for device ack",
            issued_ts_ms=now,
            acked_ts_ms=None,
        )
        db.add(record)
        db.commit()
        db.refresh(record)

        from ..mqtt_client import publish_message

        published = publish_message(
            f"pet/device/{device.id}/command",
            {
                "command_id": command_id,
                "ts_ms": now,
                "command": command,
                "params": params,
            },
        )
        if published:
            if source == "manual":
                _mark_manual_override(db, device, now)
                db.commit()
            return record, True, "ok"

        record.status = "failed"
        record.message = "mqtt publish failed"
        record.acked_ts_ms = now
        alert = Alert(
            owner_id=owner_id,
            event_id=None,
            level="warning",
            title="智能设备控制失败",
            message=f"设备 {device.id} 指令 {command} 发布失败：{record.message}",
            created_ts_ms=now,
            read=False,
        )
        db.add(alert)
        db.commit()
        db.refresh(record)
        db.refresh(alert)
        _broadcast_alert(alert)
        return record, False, record.message

    device.state = apply_device_command(device.device_type, device.state, command, params)
    if source == "manual":
        _mark_manual_override(db, device, now)
    record = ControlCommand(
        owner_id=owner_id,
        command_id=command_id,
        device_id=device.id,
        command=command,
        params={**params, "source": source},
        status="success",
        message="demo command applied",
        issued_ts_ms=now,
        acked_ts_ms=now + 180,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    manager.broadcast_sync(
        {
            "type": "device_state",
            "data": {"device_id": device.id, "online": bool(device.online), "state": device.state},
        },
        owner_id,
    )
    manager.broadcast_sync(
        {
            "type": "device_ack",
            "data": {
                "command_id": record.command_id,
                "device_id": device.id,
                "status": record.status,
                "message": record.message,
            },
        },
        owner_id,
    )
    return record, True, "ok"
