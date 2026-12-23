import asyncio
import time

from sqlalchemy.orm import Session

from ..models import Alert, Device, SensorNode
from ..ws_manager import manager
from .settings_manager import get_settings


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


def run_offline_checks(db: Session, now_ms: int | None = None) -> list[Alert]:
    now = int(now_ms if now_ms is not None else _now_ms())
    values = get_settings(db)
    threshold_s = int(values.get("offline_threshold_s", 30))
    alerts = check_offline_sensor_nodes(db, now, threshold_s)
    alerts.extend(check_offline_devices(db, now, threshold_s))
    return alerts


def run_offline_check_cycle() -> None:
    from ..database import SessionLocal

    with SessionLocal() as db:
        run_offline_checks(db)


async def offline_monitor_loop(interval_s: float = 10.0) -> None:
    while True:
        await asyncio.sleep(interval_s)
        try:
            await asyncio.to_thread(run_offline_check_cycle)
        except Exception:
            continue
