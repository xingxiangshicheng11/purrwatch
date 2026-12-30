from __future__ import annotations

from typing import Any, Optional

from sqlalchemy.orm import Session

from ..models import Alert, PirActivityRecord, SensorReading
from ..ws_manager import manager
from .time_utils import beijing_datetime, within_beijing_time_range

PIR_GAP_MS = 10_000
PIR_ALERT_COOLDOWN_MS = 60_000
PIR_ALERT_TITLE = "夜间检测到热源活动"


def _fmt_hms(ts_ms: int) -> str:
    return beijing_datetime(ts_ms).strftime("%H:%M:%S")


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


def _broadcast_pir_activity(record: PirActivityRecord) -> None:
    manager.broadcast_sync(
        {
            "type": "pir_activity",
            "data": {
                "id": record.id,
                "node_id": record.node_id,
                "start_ts_ms": record.start_ts_ms,
                "end_ts_ms": record.end_ts_ms,
                "last_true_ts_ms": record.last_true_ts_ms,
                "duration_s": record.duration_s,
                "alert_id": record.alert_id,
                "created_ts_ms": record.created_ts_ms,
                "updated_ts_ms": record.updated_ts_ms,
            },
        },
        record.owner_id,
    )


def _night_window(settings: dict[str, Any]) -> tuple[str, str]:
    return str(settings.get("pir_night_start") or "22:00"), str(settings.get("pir_night_end") or "07:00")


def within_night_window(ts_ms: int, settings: dict[str, Any]) -> bool:
    if not settings.get("pir_night_enabled", True):
        return False
    start, end = _night_window(settings)
    return within_beijing_time_range(ts_ms, [start, end])


def _start_message(node_id: str, settings: dict[str, Any], start_ts_ms: int) -> str:
    start, end = _night_window(settings)
    return (
        f"传感器节点 {node_id} 在夜间时段（{start}–{end}）检测到热源/活物活动（开始 {_fmt_hms(start_ts_ms)}）；"
        "持续检测中只记录一条，活动时段将显示在回放时间轴。"
    )


def _close_message(record: PirActivityRecord, end_ts_ms: int, duration_s: float) -> str:
    return (
        f"传感器节点 {record.node_id} 夜间检测到热源/活物活动（{_fmt_hms(record.start_ts_ms)}–{_fmt_hms(end_ts_ms)}，"
        f"持续 {int(round(duration_s))} 秒）；PIR 仅检测热源移动，不能区分猫或人。"
    )


def _open_record(db: Session, owner_id: int, node_id: str) -> Optional[PirActivityRecord]:
    return (
        db.query(PirActivityRecord)
        .filter(
            PirActivityRecord.owner_id == owner_id,
            PirActivityRecord.node_id == node_id,
            PirActivityRecord.end_ts_ms.is_(None),
        )
        .order_by(PirActivityRecord.start_ts_ms.desc(), PirActivityRecord.id.desc())
        .first()
    )


def _close_record(
    db: Session,
    record: PirActivityRecord,
    now_ms: int,
    *,
    broadcast: bool = True,
) -> PirActivityRecord:
    end_ts_ms = max(record.start_ts_ms + 1000, int(record.last_true_ts_ms) + 1000)
    duration_s = round(max(0.0, (end_ts_ms - record.start_ts_ms) / 1000.0), 1)
    record.end_ts_ms = end_ts_ms
    record.duration_s = duration_s
    record.updated_ts_ms = now_ms
    if record.alert_id is not None:
        alert = db.get(Alert, record.alert_id)
        if alert is not None:
            alert.message = _close_message(record, end_ts_ms, duration_s)
    db.commit()
    db.refresh(record)
    if broadcast:
        _broadcast_pir_activity(record)
    return record


def _find_recent_alert(db: Session, owner_id: int, node_id: str, since_ms: int) -> Optional[Alert]:
    return (
        db.query(Alert)
        .filter(
            Alert.owner_id == owner_id,
            Alert.title == PIR_ALERT_TITLE,
            Alert.created_ts_ms >= since_ms,
            Alert.message.like(f"%传感器节点 {node_id}%"),
        )
        .order_by(Alert.created_ts_ms.desc())
        .first()
    )


def process_pir_night_activity(
    db: Session,
    reading: SensorReading,
    owner_id: int,
    settings: dict[str, Any],
) -> Optional[Alert]:
    """Track night PIR motion episodes and emit one alert per episode."""
    if not str(reading.node_id or "").startswith("pir-"):
        return None
    ts_ms = int(reading.ts_ms)
    node_id = str(reading.node_id)
    motion = reading.pir_motion
    active = within_night_window(ts_ms, settings)
    open_record = _open_record(db, owner_id, node_id)

    if open_record is not None:
        expired = ts_ms - int(open_record.last_true_ts_ms) > PIR_GAP_MS
        if not active or expired:
            _close_record(db, open_record, ts_ms)
            open_record = None
        elif motion is True:
            if ts_ms > int(open_record.last_true_ts_ms):
                open_record.last_true_ts_ms = ts_ms
                open_record.updated_ts_ms = ts_ms
                db.commit()
                db.refresh(open_record)
            return None
        else:
            return None

    if not active or motion is not True:
        return None

    alert: Optional[Alert] = None
    recent_alert = _find_recent_alert(db, owner_id, node_id, ts_ms - PIR_ALERT_COOLDOWN_MS)
    if recent_alert is None:
        alert = Alert(
            owner_id=owner_id,
            event_id=None,
            level="warning",
            title=PIR_ALERT_TITLE,
            message=_start_message(node_id, settings, ts_ms),
            created_ts_ms=ts_ms,
            read=False,
        )
        db.add(alert)
        db.flush()

    record = PirActivityRecord(
        owner_id=owner_id,
        node_id=node_id,
        start_ts_ms=ts_ms,
        end_ts_ms=None,
        last_true_ts_ms=ts_ms,
        duration_s=None,
        alert_id=alert.id if alert is not None else None,
        created_ts_ms=ts_ms,
        updated_ts_ms=ts_ms,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    _broadcast_pir_activity(record)
    if alert is not None:
        db.refresh(alert)
        _broadcast_alert(alert)
    return alert


def close_stale_pir_activities(
    db: Session,
    now_ms: int,
    owner_id: Optional[int] = None,
) -> list[PirActivityRecord]:
    query = db.query(PirActivityRecord).filter(PirActivityRecord.end_ts_ms.is_(None))
    if owner_id is not None:
        query = query.filter(PirActivityRecord.owner_id == owner_id)
    closed: list[PirActivityRecord] = []
    for record in query.all():
        if now_ms - int(record.last_true_ts_ms) > PIR_GAP_MS:
            closed.append(_close_record(db, record, now_ms))
    return closed
