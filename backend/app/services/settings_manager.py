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
    "smoke_mv_threshold": 1500.0,
    "pir_night_enabled": True,
    "pir_night_start": "22:00",
    "pir_night_end": "07:00",
}


def _settings_key(user_id: int | None) -> str:
    return f"user:{user_id}" if user_id is not None else "system"


def get_settings(db: Session, user_id: int | None = None) -> dict[str, Any]:
    values = dict(DEFAULT_SETTINGS)
    row = db.get(AppSetting, _settings_key(user_id))
    if row and isinstance(row.value, dict):
        values.update(row.value)
    return values


def update_settings(
    db: Session,
    updates: dict[str, Any],
    now_ms: int,
    user_id: int | None = None,
) -> dict[str, Any]:
    current = get_settings(db, user_id)
    for key, value in updates.items():
        if value is not None and key in DEFAULT_SETTINGS:
            current[key] = value
    key = _settings_key(user_id)
    row = db.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value=current, updated_ts_ms=now_ms)
        db.add(row)
    else:
        row.value = current
        row.updated_ts_ms = now_ms
    db.commit()
    db.refresh(row)
    return current


def ensure_default_settings(db: Session, now_ms: int, user_id: int | None = None) -> None:
    key = _settings_key(user_id)
    # Session 关闭了 autoflush，pending 的 AppSetting 用 db.get 查不到；
    # 先 flush 再查，避免同一 key 被插入两次触发 UNIQUE 约束
    db.flush()
    if db.get(AppSetting, key) is None:
        db.add(AppSetting(key=key, value=dict(DEFAULT_SETTINGS), updated_ts_ms=now_ms))
        db.flush()
