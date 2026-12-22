from typing import Any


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
