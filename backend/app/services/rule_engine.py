import time
from typing import Any

from sqlalchemy.orm import Session

from ..models import AutoRule, Device, DeviceAuthorization
from .device_manager import execute_command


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


def execute_auto_rules(db: Session, values: dict[str, Any], now_ms: int | None = None) -> list[dict[str, Any]]:
    now = int(now_ms if now_ms is not None else time.time() * 1000)
    results: list[dict[str, Any]] = []
    rules = db.query(AutoRule).order_by(AutoRule.id).all()
    for rule in rules:
        device = db.get(Device, rule.device_id)
        if not device:
            continue
        auth = db.get(DeviceAuthorization, rule.device_id)
        authorized = bool(auth.authorized) if auth else False
        if not auto_control_allowed(authorized, bool(rule.enabled)):
            continue
        condition = rule.condition or {}
        if not evaluate_condition(condition, values):
            continue
        action = condition.get("action", "turn_on")
        command, ok, reason = execute_command(db, device, action, {}, source="auto", now_ms=now)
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
