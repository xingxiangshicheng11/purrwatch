from typing import Any

from sqlalchemy.orm import Session

from ..models import AppSetting

DEFAULT_SETTINGS: dict[str, Any] = {
    "temp_min_c": 18.0,
    "temp_max_c": 30.0,
    "humidity_min": 30.0,
    "humidity_max": 70.0,
    "food_low_g": 80.0,
    "water_low_g": 150.0,
    "offline_threshold_s": 30,
    "command_ack_timeout_s": 30,
    "recording_retention_days": 7,
    "recording_bitrate_limit_mbps": 3.0,
}


def get_settings(db: Session) -> dict[str, Any]:
    values = dict(DEFAULT_SETTINGS)
    row = db.get(AppSetting, "system")
    if row and isinstance(row.value, dict):
        values.update(row.value)
    return values


def update_settings(db: Session, updates: dict[str, Any], now_ms: int) -> dict[str, Any]:
    current = get_settings(db)
    for key, value in updates.items():
        if value is not None and key in DEFAULT_SETTINGS:
            current[key] = value
    row = db.get(AppSetting, "system")
    if row is None:
        row = AppSetting(key="system", value=current, updated_ts_ms=now_ms)
        db.add(row)
    else:
        row.value = current
        row.updated_ts_ms = now_ms
    db.commit()
    db.refresh(row)
    return current


def ensure_default_settings(db: Session, now_ms: int) -> None:
    if db.get(AppSetting, "system") is None:
        db.add(AppSetting(key="system", value=dict(DEFAULT_SETTINGS), updated_ts_ms=now_ms))
