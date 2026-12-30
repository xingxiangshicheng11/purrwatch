import json
import time
from typing import Any

from sqlalchemy.orm import Session

from ..models import Alert, AutoRule, ControlCommand, Device, DeviceAuthorization
from ..ws_manager import manager
from .device_manager import execute_command
from .time_utils import within_beijing_time_range

DEFAULT_AUTO_RULE_COOLDOWN_S = 60.0
_rule_state: dict[int, dict[str, Any]] = {}


def evaluate_temperature_rule(temp_c: float, threshold_c: float = 30.0) -> str:
    return "turn_on" if temp_c >= threshold_c else "keep"


def auto_control_allowed(authorized: bool, rule_enabled: bool) -> bool:
    return bool(authorized and rule_enabled)


def summarize_rule(rule: dict[str, Any]) -> str:
    metric = rule.get("metric", "temp_c")
    operator = rule.get("operator", ">=")
    value = rule.get("value", 30)
    action = rule.get("action", "turn_on")
    return f"{metric} {operator} {value} -> {action}"


def compare_value(actual: float, operator: str, expected: float) -> bool:
    if operator == ">=":
        return actual >= expected
    if operator == ">":
        return actual > expected
    if operator == "<=":
        return actual <= expected
    if operator == "<":
        return actual < expected
    if operator in {"==", "="}:
        return actual == expected
    return False


def evaluate_condition(
    condition: dict[str, Any],
    values: dict[str, Any],
    now_ms: int | None = None,
) -> bool:
    time_range = condition.get("time_range")
    if time_range is not None:
        if now_ms is None:
            now_ms = int(time.time() * 1000)
        if not within_beijing_time_range(now_ms, time_range):
            return False
    metric = condition.get("metric")
    expected = condition.get("value")
    operator = condition.get("operator", ">=")
    if metric is None or expected is None or metric not in values or values[metric] is None:
        return False
    try:
        return compare_value(float(values[metric]), str(operator), float(expected))
    except (TypeError, ValueError):
        return False


def _condition_signature(rule: AutoRule) -> tuple[str, str]:
    return (rule.description, json.dumps(rule.condition or {}, sort_keys=True, ensure_ascii=False))


def _cooldown_ms(condition: dict[str, Any]) -> int:
    raw = condition.get("cooldown_s", DEFAULT_AUTO_RULE_COOLDOWN_S)
    try:
        seconds = max(0.0, float(raw))
    except (TypeError, ValueError):
        seconds = DEFAULT_AUTO_RULE_COOLDOWN_S
    return int(seconds * 1000)


def _sustain_ms(condition: dict[str, Any]) -> int:
    raw = condition.get("sustain_s", 0)
    if isinstance(raw, bool):
        return 0
    try:
        seconds = max(0.0, float(raw))
    except (TypeError, ValueError):
        return 0
    return int(seconds * 1000)


def _action_params(condition: dict[str, Any]) -> dict[str, Any]:
    params = condition.get("params")
    result = dict(params) if isinstance(params, dict) else {}
    if "target_temp_c" in condition and "target_temp_c" not in result:
        result["target_temp_c"] = condition["target_temp_c"]
    return result


def _has_pending_command(db: Session, device_id: str) -> bool:
    return (
        db.query(ControlCommand.id)
        .filter(ControlCommand.device_id == device_id, ControlCommand.status == "pending")
        .first()
        is not None
    )


def _create_manual_override_reminder(
    db: Session,
    device: Device,
    rule: AutoRule,
    now: int,
) -> Alert | None:
    override_ts = device.manual_override_ts_ms
    if override_ts is None:
        return None
    query = db.query(Alert).filter(
        Alert.owner_id == device.owner_id,
        Alert.title == "自动控制已暂停，请重新授权",
        Alert.created_ts_ms >= override_ts,
        Alert.message.like(f"%{device.id}%"),
    )
    if query.first() is not None:
        return None
    alert = Alert(
        owner_id=device.owner_id,
        event_id=None,
        level="warning",
        title="自动控制已暂停，请重新授权",
        message=(
            f"设备 {device.name}（{device.id}）手动控制后，条件仍满足自动规则“{rule.description}”，"
            "如需恢复自动控制请重新授权"
        ),
        created_ts_ms=now,
        read=False,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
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
    return alert


def _create_rule_notice(db: Session, rule: AutoRule, device: Device, now: int) -> Alert:
    alert = Alert(
        owner_id=rule.owner_id if rule.owner_id is not None else device.owner_id,
        event_id=None,
        level="warning",
        title=f"自动规则提醒：{rule.description}"[:128],
        message=f"设备「{device.name}」的自动规则「{rule.description}」已满足条件，请及时查看。",
        created_ts_ms=now,
        read=False,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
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
    return alert


def execute_auto_rules(
    db: Session,
    values: dict[str, Any],
    now_ms: int | None = None,
    owner_id: int | None = None,
) -> list[dict[str, Any]]:
    now = int(now_ms if now_ms is not None else time.time() * 1000)
    results: list[dict[str, Any]] = []
    query = db.query(AutoRule)
    if owner_id is not None:
        query = query.filter(AutoRule.owner_id == owner_id)
    rules = query.order_by(AutoRule.id).all()
    current_rule_ids = {rule.id for rule in rules}
    for rule_id in list(_rule_state):
        if rule_id not in current_rule_ids:
            _rule_state.pop(rule_id, None)
    for rule in rules:
        device = db.get(Device, rule.device_id)
        if not device:
            continue
        auth = db.get(DeviceAuthorization, rule.device_id)
        authorized = bool(auth.authorized) if auth else False
        condition = rule.condition or {}
        if not rule.enabled:
            continue
        condition_met = evaluate_condition(condition, values, now_ms=now)
        if not authorized:
            if device.manual_override_ts_ms is not None and condition_met:
                _create_manual_override_reminder(db, device, rule, now)
            continue
        signature = _condition_signature(rule)
        state = _rule_state.get(rule.id)
        if state is None or state.get("signature") != signature:
            state = {"signature": signature, "last_triggered_ts_ms": None, "met_since_ts_ms": None}
            _rule_state[rule.id] = state
        if not condition_met:
            state["met_since_ts_ms"] = None
            continue
        if state.get("met_since_ts_ms") is None:
            state["met_since_ts_ms"] = now
        if now - int(state["met_since_ts_ms"]) < _sustain_ms(condition):
            continue
        last_triggered = state.get("last_triggered_ts_ms")
        if last_triggered is not None and now - int(last_triggered) < _cooldown_ms(condition):
            continue
        action = condition.get("action", "turn_on")
        if action == "notify":
            alert = _create_rule_notice(db, rule, device, now)
            state["last_triggered_ts_ms"] = now
            state["met_since_ts_ms"] = None
            results.append(
                {
                    "rule_id": rule.id,
                    "device_id": device.id,
                    "command": action,
                    "ok": True,
                    "message": "rule notice created",
                    "alert_id": alert.id,
                }
            )
            continue
        if _has_pending_command(db, device.id):
            continue
        command, ok, reason = execute_command(db, device, action, _action_params(condition), source="auto", now_ms=now)
        state["last_triggered_ts_ms"] = now
        state["met_since_ts_ms"] = None
        results.append(
            {
                "rule_id": rule.id,
                "device_id": device.id,
                "command": action,
                "ok": ok,
                "message": reason,
                "command_id": command.command_id,
            }
        )
    return results
