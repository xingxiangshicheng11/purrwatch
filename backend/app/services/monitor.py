import asyncio
import time

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import ActivityRecord, Alert, ControlCommand, Device, Event, SensorNode
from ..ws_manager import manager
from .event_engine import (
    ACTIVITY_BASELINE_DAYS,
    ACTIVITY_CURRENT_WINDOW_MS,
    ACTIVITY_DROP_THRESHOLD_RATIO,
    INACTIVITY_THRESHOLD_MS,
    detect_activity_drop,
    detect_inactivity,
)
from .recording_manager import run_recording_cleanup
from .settings_manager import get_settings

MS_PER_DAY = 24 * 3600 * 1000


def _now_ms() -> int:
    return int(time.time() * 1000)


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
        }
    )


def _broadcast_device_ack(command: ControlCommand) -> None:
    manager.broadcast_sync(
        {
            "type": "device_ack",
            "data": {
                "command_id": command.command_id,
                "device_id": command.device_id,
                "status": command.status,
                "message": command.message,
            },
        }
    )


def check_offline_sensor_nodes(db: Session, now_ms: int, threshold_s: int) -> list[Alert]:
    cutoff_ms = now_ms - threshold_s * 1000
    alerts: list[Alert] = []
    changed = False
    nodes = db.query(SensorNode).filter(SensorNode.online.is_(True)).all()
    for node in nodes:
        if node.last_seen_ts_ms is None or node.last_seen_ts_ms >= cutoff_ms:
            continue
        node.online = False
        node.updated_ts_ms = now_ms
        alert = Alert(
            event_id=None,
            level="warning",
            title="传感器离线",
            message=f"传感器节点 {node.node_id} 超过 {threshold_s} 秒未上报数据",
            created_ts_ms=now_ms,
            read=False,
        )
        db.add(alert)
        alerts.append(alert)
        changed = True
    if changed:
        db.commit()
        for alert in alerts:
            db.refresh(alert)
            _broadcast_alert(alert)
    return alerts


def check_offline_devices(db: Session, now_ms: int, threshold_s: int) -> list[Alert]:
    cutoff_ms = now_ms - threshold_s * 1000
    alerts: list[Alert] = []
    offline_devices: list[Device] = []
    devices = db.query(Device).filter(Device.online.is_(True)).all()
    for device in devices:
        if device.last_seen_ts_ms is None or device.last_seen_ts_ms >= cutoff_ms:
            continue
        device.online = False
        offline_devices.append(device)
        alert = Alert(
            event_id=None,
            level="warning",
            title="智能设备离线",
            message=f"设备 {device.name}（{device.id}）超过 {threshold_s} 秒未上报状态",
            created_ts_ms=now_ms,
            read=False,
        )
        db.add(alert)
        alerts.append(alert)
    if alerts:
        db.commit()
        for alert in alerts:
            db.refresh(alert)
            _broadcast_alert(alert)
        for device in offline_devices:
            db.refresh(device)
            manager.broadcast_sync(
                {
                    "type": "device_state",
                    "data": {"device_id": device.id, "online": device.online, "state": device.state},
                }
            )
    return alerts


def check_command_ack_timeouts(db: Session, now_ms: int, timeout_s: int) -> list[Alert]:
    cutoff_ms = now_ms - timeout_s * 1000
    alerts: list[Alert] = []
    timed_out: list[ControlCommand] = []
    commands = (
        db.query(ControlCommand)
        .filter(ControlCommand.status == "pending", ControlCommand.issued_ts_ms <= cutoff_ms)
        .all()
    )
    for command in commands:
        command.status = "failed"
        command.message = f"device ack timeout ({timeout_s}s)"
        command.acked_ts_ms = now_ms
        alert = Alert(
            event_id=None,
            level="warning",
            title="智能设备控制失败",
            message=f"设备 {command.device_id} 指令 {command.command} 执行超时：超过 {timeout_s} 秒未收到设备回执",
            created_ts_ms=now_ms,
            read=False,
        )
        db.add(alert)
        alerts.append(alert)
        timed_out.append(command)
    if alerts:
        db.commit()
        for alert in alerts:
            db.refresh(alert)
            _broadcast_alert(alert)
        for command in timed_out:
            db.refresh(command)
            _broadcast_device_ack(command)
    return alerts


def latest_activity_ts_ms(db: Session, now_ms: int | None = None) -> int | None:
    open_activity = db.query(ActivityRecord.id).filter(ActivityRecord.leave_ts_ms.is_(None)).first()
    now = int(now_ms if now_ms is not None else _now_ms())
    if open_activity is not None:
        return now
    latest_activity = db.query(func.max(func.coalesce(ActivityRecord.leave_ts_ms, ActivityRecord.enter_ts_ms))).scalar()
    latest_event = db.query(func.max(Event.end_ts_ms)).scalar()
    candidates = [int(value) for value in (latest_activity, latest_event) if value is not None]
    return max(candidates) if candidates else None


def check_inactivity(db: Session, now_ms: int) -> list[Alert]:
    last_activity = latest_activity_ts_ms(db, now_ms)
    if not detect_inactivity(last_activity, now_ms, INACTIVITY_THRESHOLD_MS):
        return []
    assert last_activity is not None
    existing = db.query(Alert).filter(Alert.title == "长时间未检测到活动", Alert.created_ts_ms >= last_activity).first()
    if existing is not None:
        return []
    hours = INACTIVITY_THRESHOLD_MS // (3600 * 1000)
    alert = Alert(
        event_id=None,
        level="warning",
        title="长时间未检测到活动",
        message=f"距离最近一次检测到活动已超过 {hours} 小时，请关注宠物状态",
        created_ts_ms=now_ms,
        read=False,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    _broadcast_alert(alert)
    return [alert]


def check_activity_drop(db: Session, now_ms: int) -> list[Alert]:
    current_start_ms = now_ms - ACTIVITY_CURRENT_WINDOW_MS
    baseline_end_ms = current_start_ms
    baseline_start_ms = baseline_end_ms - ACTIVITY_BASELINE_DAYS * MS_PER_DAY
    current_count = (
        db.query(ActivityRecord)
        .filter(ActivityRecord.enter_ts_ms >= current_start_ms, ActivityRecord.enter_ts_ms <= now_ms)
        .count()
    )
    baseline_total = (
        db.query(ActivityRecord)
        .filter(
            ActivityRecord.enter_ts_ms >= baseline_start_ms,
            ActivityRecord.enter_ts_ms < baseline_end_ms,
        )
        .count()
    )
    baseline_daily = baseline_total / ACTIVITY_BASELINE_DAYS
    if not detect_activity_drop(current_count, baseline_daily, ACTIVITY_DROP_THRESHOLD_RATIO):
        return []
    dedupe_since = now_ms - ACTIVITY_CURRENT_WINDOW_MS
    existing = db.query(Alert).filter(Alert.title == "活动量明显下降", Alert.created_ts_ms >= dedupe_since).first()
    if existing is not None:
        return []
    alert = Alert(
        event_id=None,
        level="warning",
        title="活动量明显下降",
        message=(
            f"最近 24 小时检测到活动 {current_count} 次，"
            f"低于近 {ACTIVITY_BASELINE_DAYS} 天日均 {baseline_daily:.1f} 次的 50%，请关注宠物状态"
        ),
        created_ts_ms=now_ms,
        read=False,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    _broadcast_alert(alert)
    return [alert]


def run_offline_checks(db: Session, now_ms: int | None = None) -> list[Alert]:
    now = int(now_ms if now_ms is not None else _now_ms())
    values = get_settings(db)
    threshold_s = int(values.get("offline_threshold_s", 30))
    alerts = check_offline_sensor_nodes(db, now, threshold_s)
    alerts.extend(check_offline_devices(db, now, threshold_s))
    return alerts


def run_attention_checks(db: Session, now_ms: int | None = None) -> list[Alert]:
    now = int(now_ms if now_ms is not None else _now_ms())
    alerts = check_inactivity(db, now)
    alerts.extend(check_activity_drop(db, now))
    return alerts


def run_command_timeout_checks(db: Session, now_ms: int | None = None) -> list[Alert]:
    now = int(now_ms if now_ms is not None else _now_ms())
    values = get_settings(db)
    timeout_s = int(values.get("command_ack_timeout_s", 30))
    return check_command_ack_timeouts(db, now, timeout_s)


def run_monitor_cycle() -> None:
    from ..database import SessionLocal

    with SessionLocal() as db:
        run_offline_checks(db)
        run_attention_checks(db)
        run_command_timeout_checks(db)


async def monitor_loop(interval_s: float = 10.0) -> None:
    while True:
        await asyncio.sleep(interval_s)
        try:
            await asyncio.to_thread(run_monitor_cycle)
        except Exception:
            continue


def run_recording_cleanup_cycle() -> None:
    from ..database import SessionLocal

    with SessionLocal() as db:
        run_recording_cleanup(db, _now_ms())


async def recording_cleanup_loop(interval_s: float = 3600.0) -> None:
    while True:
        try:
            await asyncio.to_thread(run_recording_cleanup_cycle)
        except Exception:
            pass
        await asyncio.sleep(interval_s)
