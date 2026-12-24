import json
import time
from typing import Any

from sqlalchemy.orm import Session

from ..models import AutoRule, ControlCommand, Device, DeviceAuthorization
from .device_manager import execute_command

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


def evaluate_condition(condition: dict[str, Any], values: dict[str, Any]) -> bool:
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


def _has_pending_command(db: Session, device_id: str) -> bool:
    return (
        db.query(ControlCommand.id)
        .filter(ControlCommand.device_id == device_id, ControlCommand.status == "pending")
        .first()
        is not None
    )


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
        if not auto_control_allowed(authorized, bool(rule.enabled)):
            continue
        condition = rule.condition or {}
        signature = _condition_signature(rule)
        state = _rule_state.get(rule.id)
        if state is None or state.get("signature") != signature:
            state = {"signature": signature, "last_triggered_ts_ms": None}
            _rule_state[rule.id] = state
        if not evaluate_condition(condition, values):
            continue
        last_triggered = state.get("last_triggered_ts_ms")
        if last_triggered is not None and now - int(last_triggered) < _cooldown_ms(condition):
            continue
        if _has_pending_command(db, device.id):
            continue
        action = condition.get("action", "turn_on")
        command, ok, reason = execute_command(db, device, action, {}, source="auto", now_ms=now)
        state["last_triggered_ts_ms"] = now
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
