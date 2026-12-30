import asyncio
import time

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..models import ActivityRecord, Alert, Camera, ControlCommand, Device, Event, SensorNode, User
from ..ws_manager import manager
from .event_engine import (
    ACTIVITY_BASELINE_DAYS,
    ACTIVITY_CURRENT_WINDOW_MS,
    ACTIVITY_DROP_THRESHOLD_RATIO,
    INACTIVITY_THRESHOLD_MS,
    detect_activity_drop,
    detect_inactivity,
)
from .pir_night import close_stale_pir_activities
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
        },
        alert.owner_id,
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
        },
        command.owner_id,
    )


def check_offline_sensor_nodes(
    db: Session,
    now_ms: int,
    threshold_s: int,
    owner_id: int | None = None,
) -> list[Alert]:
    cutoff_ms = now_ms - threshold_s * 1000
    alerts: list[Alert] = []
    offline_nodes: list[SensorNode] = []
    changed = False
    query = db.query(SensorNode).filter(SensorNode.online.is_(True))
    if owner_id is not None:
        query = query.filter(SensorNode.owner_id == owner_id)
    nodes = query.all()
    for node in nodes:
        if node.last_seen_ts_ms is None or node.last_seen_ts_ms >= cutoff_ms:
            continue
        node.online = False
        node.updated_ts_ms = now_ms
        offline_nodes.append(node)
        alert = Alert(
            owner_id=node.owner_id,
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
        for node in offline_nodes:
            db.refresh(node)
            manager.broadcast_sync(
                {
                    "type": "sensor_state",
                    "data": {
                        "node_id": node.node_id,
                        "online": bool(node.online),
                        "last_seen_ts_ms": node.last_seen_ts_ms,
                        "sampling_mode": node.sampling_mode,
                    },
                },
                node.owner_id,
            )
    return alerts


def check_offline_devices(
    db: Session,
    now_ms: int,
    threshold_s: int,
    owner_id: int | None = None,
) -> list[Alert]:
    cutoff_ms = now_ms - threshold_s * 1000
    alerts: list[Alert] = []
    offline_devices: list[Device] = []
    query = db.query(Device).filter(Device.online.is_(True))
    if owner_id is not None:
        query = query.filter(Device.owner_id == owner_id)
    devices = query.all()
    for device in devices:
        if device.last_seen_ts_ms is None or device.last_seen_ts_ms >= cutoff_ms:
            continue
        device.online = False
        offline_devices.append(device)
        alert = Alert(
            owner_id=device.owner_id,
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
                },
                device.owner_id,
            )
    return alerts


def check_offline_cameras(
    db: Session,
    now_ms: int,
    threshold_s: int,
    owner_id: int | None = None,
) -> list[Alert]:
    cutoff_ms = now_ms - threshold_s * 1000
    alerts: list[Alert] = []
    offline_cameras: list[Camera] = []
    query = db.query(Camera).filter(Camera.status == "online")
    if owner_id is not None:
        query = query.filter(Camera.owner_id == owner_id)
    for camera in query.all():
        if camera.last_seen_ts_ms is None or camera.last_seen_ts_ms >= cutoff_ms:
            continue
        camera.status = "offline"
        offline_cameras.append(camera)
        alert = Alert(
            owner_id=camera.owner_id,
            event_id=None,
            level="warning",
            title="摄像头离线",
            message=f"摄像头 {camera.name}（{camera.id}）超过 {threshold_s} 秒未上报心跳",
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
        for camera in offline_cameras:
            db.refresh(camera)
            manager.broadcast_sync(
                {
                    "type": "camera_state",
                    "data": {
                        "camera_id": camera.id,
                        "status": camera.status,
                        "online": False,
                        "last_seen_ts_ms": camera.last_seen_ts_ms,
                    },
                },
                camera.owner_id,
            )
    return alerts


def check_command_ack_timeouts(
    db: Session,
    now_ms: int,
    timeout_s: int,
    owner_id: int | None = None,
) -> list[Alert]:
    cutoff_ms = now_ms - timeout_s * 1000
    alerts: list[Alert] = []
    timed_out: list[ControlCommand] = []
    query = db.query(ControlCommand).filter(
        ControlCommand.status == "pending", ControlCommand.issued_ts_ms <= cutoff_ms
    )
    if owner_id is not None:
        query = query.filter(ControlCommand.owner_id == owner_id)
    commands = query.all()
    for command in commands:
        command.status = "failed"
        command.message = f"device ack timeout ({timeout_s}s)"
        command.acked_ts_ms = now_ms
        alert = Alert(
            owner_id=command.owner_id if command.owner_id is not None else owner_id,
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


def latest_activity_ts_ms(
    db: Session,
    now_ms: int | None = None,
    owner_id: int | None = None,
) -> int | None:
    open_query = db.query(ActivityRecord.id).filter(ActivityRecord.leave_ts_ms.is_(None))
    if owner_id is not None:
        open_query = open_query.filter(ActivityRecord.owner_id == owner_id)
    open_activity = open_query.first()
    now = int(now_ms if now_ms is not None else _now_ms())
    if open_activity is not None:
        return now
    activity_query = db.query(func.max(func.coalesce(ActivityRecord.leave_ts_ms, ActivityRecord.enter_ts_ms)))
    event_query = db.query(func.max(Event.end_ts_ms))
    if owner_id is not None:
        activity_query = activity_query.filter(ActivityRecord.owner_id == owner_id)
        event_query = event_query.filter(Event.owner_id == owner_id)
    latest_activity = activity_query.scalar()
    latest_event = event_query.scalar()
    candidates = [int(value) for value in (latest_activity, latest_event) if value is not None]
    return max(candidates) if candidates else None


def check_inactivity(db: Session, now_ms: int, owner_id: int | None = None) -> list[Alert]:
    last_activity = latest_activity_ts_ms(db, now_ms, owner_id=owner_id)
    if not detect_inactivity(last_activity, now_ms, INACTIVITY_THRESHOLD_MS):
        return []
    assert last_activity is not None
    query = db.query(Alert).filter(Alert.title == "长时间未检测到活动", Alert.created_ts_ms >= last_activity)
    if owner_id is not None:
        query = query.filter(Alert.owner_id == owner_id)
    if query.first() is not None:
        return []
    hours = INACTIVITY_THRESHOLD_MS // (3600 * 1000)
    alert = Alert(
        owner_id=owner_id,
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


def check_activity_drop(db: Session, now_ms: int, owner_id: int | None = None) -> list[Alert]:
    current_start_ms = now_ms - ACTIVITY_CURRENT_WINDOW_MS
    baseline_end_ms = current_start_ms
    baseline_start_ms = baseline_end_ms - ACTIVITY_BASELINE_DAYS * MS_PER_DAY
    current_query = db.query(ActivityRecord).filter(
        ActivityRecord.enter_ts_ms >= current_start_ms, ActivityRecord.enter_ts_ms <= now_ms
    )
    baseline_query = db.query(ActivityRecord).filter(
        ActivityRecord.enter_ts_ms >= baseline_start_ms,
        ActivityRecord.enter_ts_ms < baseline_end_ms,
    )
    if owner_id is not None:
        current_query = current_query.filter(ActivityRecord.owner_id == owner_id)
        baseline_query = baseline_query.filter(ActivityRecord.owner_id == owner_id)
    current_count = current_query.count()
    baseline_total = baseline_query.count()
    baseline_daily = baseline_total / ACTIVITY_BASELINE_DAYS
    if not detect_activity_drop(current_count, baseline_daily, ACTIVITY_DROP_THRESHOLD_RATIO):
        return []
    dedupe_since = now_ms - ACTIVITY_CURRENT_WINDOW_MS
    existing_query = db.query(Alert).filter(Alert.title == "活动量明显下降", Alert.created_ts_ms >= dedupe_since)
    if owner_id is not None:
        existing_query = existing_query.filter(Alert.owner_id == owner_id)
    if existing_query.first() is not None:
        return []
    alert = Alert(
        owner_id=owner_id,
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


def run_offline_checks(
    db: Session,
    now_ms: int | None = None,
    owner_id: int | None = None,
) -> list[Alert]:
    now = int(now_ms if now_ms is not None else _now_ms())
    values = get_settings(db, user_id=owner_id)
    threshold_s = int(values.get("offline_threshold_s", 30))
    alerts = check_offline_sensor_nodes(db, now, threshold_s, owner_id=owner_id)
    alerts.extend(check_offline_devices(db, now, threshold_s, owner_id=owner_id))
    alerts.extend(check_offline_cameras(db, now, threshold_s, owner_id=owner_id))
    return alerts


def run_attention_checks(
    db: Session,
    now_ms: int | None = None,
    owner_id: int | None = None,
) -> list[Alert]:
    now = int(now_ms if now_ms is not None else _now_ms())
    alerts = check_inactivity(db, now, owner_id=owner_id)
    alerts.extend(check_activity_drop(db, now, owner_id=owner_id))
    return alerts


def run_command_timeout_checks(
    db: Session,
    now_ms: int | None = None,
    owner_id: int | None = None,
) -> list[Alert]:
    now = int(now_ms if now_ms is not None else _now_ms())
    values = get_settings(db, user_id=owner_id)
    timeout_s = int(values.get("command_ack_timeout_s", 30))
    return check_command_ack_timeouts(db, now, timeout_s, owner_id=owner_id)


def run_monitor_cycle() -> None:
    from ..database import SessionLocal

    with SessionLocal() as db:
        user_ids = [user.id for user in db.query(User).all()]
        now = _now_ms()
        for user_id in user_ids:
            run_offline_checks(db, owner_id=user_id)
            run_attention_checks(db, owner_id=user_id)
            run_command_timeout_checks(db, owner_id=user_id)
            close_stale_pir_activities(db, now, owner_id=user_id)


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
        user_ids = [user.id for user in db.query(User).all()]
        now = _now_ms()
        for user_id in user_ids:
            run_recording_cleanup(db, now, owner_id=user_id)


async def recording_cleanup_loop(interval_s: float = 3600.0) -> None:
    while True:
        try:
            await asyncio.to_thread(run_recording_cleanup_cycle)
        except Exception:
            pass
        await asyncio.sleep(interval_s)
