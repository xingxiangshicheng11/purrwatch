import math
import time
import uuid
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..config import settings as app_settings
from ..models import (
    ActivityRecord,
    Alert,
    Camera,
    Cat,
    ControlCommand,
    Device,
    Event,
    SensorNode,
    SensorReading,
)
from ..ws_manager import manager
from .cat_refs import resolve_cat
from .device_manager import feed_weight_delta_g
from .event_engine import (
    WATER_TIP_ZONE_DROP_G,
    build_feeding_event,
    detect_water_bowl_tipped_in_zone,
    should_confirm_feeding,
)
from .pir_night import process_pir_night_activity
from .rule_engine import execute_auto_rules
from .settings_manager import get_settings
from .tracking import set_latest_tracking

_active_zones: dict[tuple[str, str, Any], dict[str, Any]] = {}
_zone_groups: dict[tuple[str, str], dict[str, Any]] = {}


def _now_ms() -> int:
    return int(time.time() * 1000)


def _parse_ts_ms(value: Any, now_ms: int) -> Optional[int]:
    """Resolve a payload timestamp: missing/null/0 use server time; malformed values are rejected."""
    if isinstance(value, bool):
        return None
    if value is None or value == 0 or value == "":
        return now_ms
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        if math.isfinite(value) and value > 0:
            return int(value)
        return None
    return None


def _ai_identity_auto_enabled() -> bool:
    return str(getattr(app_settings, "ai_identity_mode", "auto")).strip().lower() == "auto"


def _resolve_ai_cat_identity(
    db: Session,
    owner_id: int,
    payload: dict[str, Any],
    cats: list[Cat] | None = None,
) -> tuple[Optional[str], str, Optional[str]]:
    if not _ai_identity_auto_enabled():
        return None, "uncertain", None
    identity = str(payload.get("identity") or "uncertain").strip().lower()
    if identity != "confirmed":
        return None, "uncertain", None
    candidate = payload.get("cat_id")
    if candidate in (None, "", "unknown"):
        candidate = payload.get("cat_name")
    if isinstance(candidate, bool) or not isinstance(candidate, (int, str)):
        return None, "uncertain", None
    matched = resolve_cat(db, str(candidate), cats=cats, owner_id=owner_id)
    if matched is None:
        return None, "uncertain", None
    return str(matched.id), "confirmed", matched.name


def _parse_finite_float(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    parsed = float(value)
    return parsed if math.isfinite(parsed) else None


def _allowed_sensor_fields(node_id: str) -> Optional[frozenset[str]]:
    """Board-specific field isolation for BearPi N5/N6 node prefixes; legacy nodes keep all fields."""
    if node_id.startswith("env-"):
        return frozenset({"temp_c", "humidity", "illuminance"})
    if node_id.startswith("pir-"):
        return frozenset({"pir_motion"})
    if node_id.startswith("smoke-"):
        return frozenset({"smoke_mv", "smoke_alarm"})
    return None


def _alert_exists(db: Session, title: str, since_ms: int, source: str | None = None) -> bool:
    query = db.query(Alert).filter(Alert.title == title, Alert.created_ts_ms >= since_ms)
    if source:
        query = query.filter(Alert.message.like(f"%{source}%"))
    return query.first() is not None


def _broadcast_event(event: Event) -> None:
    manager.broadcast_sync(
        {
            "type": "event",
            "data": {
                "id": event.id,
                "camera_id": event.camera_id,
                "event_type": event.event_type,
                "category": event.category,
                "cat_id": event.cat_id,
                "identity": event.identity,
                "start_ts_ms": event.start_ts_ms,
                "end_ts_ms": event.end_ts_ms,
            },
        },
        event.owner_id,
    )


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


def _broadcast_telemetry(reading: SensorReading, owner_id: int) -> None:
    manager.broadcast_sync(
        {
            "type": "telemetry",
            "data": {
                "id": reading.id,
                "node_id": reading.node_id,
                "ts_ms": reading.ts_ms,
                "food_g": reading.food_g,
                "water_g": reading.water_g,
                "temp_c": reading.temp_c,
                "humidity": reading.humidity,
                "illuminance": reading.illuminance,
                "pir_motion": reading.pir_motion,
                "smoke_mv": reading.smoke_mv,
                "smoke_alarm": reading.smoke_alarm,
                "sampling_mode": reading.sampling_mode,
            },
        },
        owner_id,
    )


def _broadcast_sensor_state(node: SensorNode, owner_id: int | None = None) -> None:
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
        owner_id if owner_id is not None else node.owner_id,
    )


def _handle_smoke_alarm(
    db: Session,
    reading: SensorReading,
    owner_id: int,
    settings: dict[str, Any],
    ts_ms: int,
) -> None:
    threshold = float(settings.get("smoke_mv_threshold", 1500.0))
    high_voltage = reading.smoke_mv is not None and reading.smoke_mv >= threshold
    if not (reading.smoke_alarm is True or high_voltage):
        return
    source = f"传感器节点 {reading.node_id}"
    if _alert_exists(db, "烟雾异常", ts_ms - 60_000, source=source):
        return
    camera = (
        db.query(Camera)
        .filter(Camera.owner_id == owner_id)
        .order_by(Camera.created_ts_ms.asc(), Camera.id.asc())
        .first()
    )
    now = _now_ms()
    event = None
    if camera is not None:
        event = Event(
            id=f"evt-smoke-{uuid.uuid4().hex[:10]}",
            owner_id=owner_id,
            camera_id=camera.id,
            event_type="anomaly_smoke",
            category="anomaly",
            cat_id=None,
            identity="uncertain",
            confidence=1.0,
            start_ts_ms=ts_ms,
            end_ts_ms=ts_ms,
            weight_change_g=None,
            clip_path=None,
            meta={
                "source": "smoke_sensor",
                "node_id": reading.node_id,
                "smoke_mv": reading.smoke_mv,
                "smoke_alarm": reading.smoke_alarm,
                "threshold_mv": threshold,
            },
            created_ts_ms=now,
        )
        db.add(event)
    detail = (
        f"烟雾读数 {reading.smoke_mv}mV（阈值 {threshold}mV）" if reading.smoke_mv is not None else "设备上报烟雾报警"
    )
    alert = Alert(
        owner_id=owner_id,
        event_id=event.id if event is not None else None,
        level="critical",
        title="烟雾异常",
        message=f"{source}：检测到烟雾异常，{detail}",
        created_ts_ms=ts_ms,
        read=False,
    )
    db.add(alert)
    db.commit()
    if event is not None:
        db.refresh(event)
        _broadcast_event(event)
    db.refresh(alert)
    _broadcast_alert(alert)


def ingest_telemetry(
    db: Session, payload: dict[str, Any], expected_node_id: Optional[str] = None
) -> Optional[SensorReading]:
    now = _now_ms()
    raw_node_id = payload.get("node_id")
    if not isinstance(raw_node_id, str) or not raw_node_id:
        return None
    node_id = raw_node_id
    if expected_node_id is not None and node_id != expected_node_id:
        return None
    node = db.get(SensorNode, node_id)
    if node is None or node.owner_id is None:
        return None
    owner_id = int(node.owner_id)
    ts_ms = _parse_ts_ms(payload.get("ts_ms"), now)
    if ts_ms is None:
        return None
    existing = db.query(SensorReading).filter(SensorReading.node_id == node_id, SensorReading.ts_ms == ts_ms).first()
    if existing is not None:
        was_online = bool(node.online)
        node.online = True
        if node.last_seen_ts_ms is None or ts_ms > node.last_seen_ts_ms:
            node.last_seen_ts_ms = ts_ms
        node.updated_ts_ms = now
        db.commit()
        db.refresh(node)
        db.refresh(existing)
        if not was_online:
            _broadcast_sensor_state(node, owner_id)
        return existing
    allowed_fields = _allowed_sensor_fields(node_id)

    def sensor_field(name: str) -> Any:
        if allowed_fields is not None and name not in allowed_fields:
            return None
        return payload.get(name)

    raw_pir = sensor_field("pir_motion")
    pir_motion = None
    if isinstance(raw_pir, bool):
        pir_motion = raw_pir
    elif isinstance(raw_pir, (int, float)) and raw_pir in (0, 1):
        pir_motion = bool(raw_pir)
    raw_smoke_alarm = sensor_field("smoke_alarm")
    smoke_alarm = None
    if isinstance(raw_smoke_alarm, bool):
        smoke_alarm = raw_smoke_alarm
    elif isinstance(raw_smoke_alarm, (int, float)) and raw_smoke_alarm in (0, 1):
        smoke_alarm = bool(raw_smoke_alarm)
    raw_smoke_mv = sensor_field("smoke_mv")
    smoke_mv = None
    if isinstance(raw_smoke_mv, (int, float)) and not isinstance(raw_smoke_mv, bool):
        parsed_smoke_mv = float(raw_smoke_mv)
        if math.isfinite(parsed_smoke_mv):
            smoke_mv = round(parsed_smoke_mv, 1)
    reading = SensorReading(
        owner_id=owner_id,
        node_id=node_id,
        ts_ms=ts_ms,
        food_g=_parse_finite_float(sensor_field("food_g")),
        water_g=_parse_finite_float(sensor_field("water_g")),
        temp_c=_parse_finite_float(sensor_field("temp_c")),
        humidity=_parse_finite_float(sensor_field("humidity")),
        illuminance=_parse_finite_float(sensor_field("illuminance")),
        pir_motion=pir_motion,
        smoke_mv=smoke_mv,
        smoke_alarm=smoke_alarm,
        sampling_mode=str(payload.get("sampling_mode") or "normal"),
    )
    was_online = bool(node.online)
    db.add(reading)
    node.online = True
    if node.last_seen_ts_ms is None or ts_ms >= node.last_seen_ts_ms:
        node.last_seen_ts_ms = ts_ms
    node.sampling_mode = reading.sampling_mode
    node.updated_ts_ms = now
    db.commit()
    db.refresh(reading)
    db.refresh(node)
    _broadcast_telemetry(reading, owner_id)
    if not was_online:
        _broadcast_sensor_state(node, owner_id)

    settings = get_settings(db, owner_id)
    process_pir_night_activity(db, reading, owner_id, settings)
    alerts: list[Alert] = []
    source = f"传感器节点 {node_id}"
    checks = [
        (
            reading.temp_c is not None and reading.temp_c > settings["temp_max_c"],
            "室内温度过高",
            f"{source}：当前温度 {reading.temp_c}℃ 超过上限 {settings['temp_max_c']}℃",
            "warning",
        ),
        (
            reading.temp_c is not None and reading.temp_c < settings["temp_min_c"],
            "室内温度过低",
            f"{source}：当前温度 {reading.temp_c}℃ 低于下限 {settings['temp_min_c']}℃",
            "warning",
        ),
        (
            reading.humidity is not None and reading.humidity > settings["humidity_max"],
            "室内湿度过高",
            f"{source}：当前湿度 {reading.humidity}% 超过上限 {settings['humidity_max']}%",
            "warning",
        ),
        (
            reading.humidity is not None and reading.humidity < settings["humidity_min"],
            "室内湿度过低",
            f"{source}：当前湿度 {reading.humidity}% 低于下限 {settings['humidity_min']}%",
            "warning",
        ),
        (
            reading.food_g is not None and reading.food_g < settings["food_low_g"],
            "食盆重量偏低",
            f"{source}：当前食盆重量 {reading.food_g}g 低于提醒值 {settings['food_low_g']}g",
            "warning",
        ),
        (
            reading.water_g is not None and reading.water_g < settings["water_low_g"],
            "水盆重量偏低",
            f"{source}：当前水盆重量 {reading.water_g}g 低于提醒值 {settings['water_low_g']}g",
            "warning",
        ),
    ]
    for condition, title, message, level in checks:
        if condition and not _alert_exists(db, title, ts_ms - 60_000, source=source):
            alert = Alert(
                owner_id=owner_id,
                event_id=None,
                level=level,
                title=title,
                message=message,
                created_ts_ms=ts_ms,
                read=False,
            )
            db.add(alert)
            alerts.append(alert)
    if alerts:
        db.commit()
        for alert in alerts:
            db.refresh(alert)
            _broadcast_alert(alert)

    _handle_smoke_alarm(db, reading, owner_id, settings, ts_ms)

    activity_count = (
        db.query(ActivityRecord)
        .filter(
            ActivityRecord.owner_id == owner_id,
            ActivityRecord.enter_ts_ms >= ts_ms - 24 * 3600 * 1000,
            ActivityRecord.enter_ts_ms <= ts_ms,
        )
        .count()
    )
    execute_auto_rules(
        db,
        {
            "temp_c": reading.temp_c,
            "humidity": reading.humidity,
            "food_g": reading.food_g,
            "water_g": reading.water_g,
            "illuminance": reading.illuminance,
            "pir_motion": reading.pir_motion,
            "activity_count": activity_count,
        },
        now_ms=ts_ms,
        owner_id=owner_id,
    )
    return reading


def ingest_ai_event(db: Session, payload: dict[str, Any]) -> Optional[Event]:
    event_id = str(payload.get("event_id") or f"evt-{uuid.uuid4().hex[:10]}")
    existing = db.get(Event, event_id)
    if existing:
        return existing
    now = _now_ms()
    camera_id = str(payload.get("camera_id") or "cam_bowls")
    camera = db.get(Camera, camera_id)
    if camera is None or camera.owner_id is None:
        return None
    owner_id = int(camera.owner_id)
    category = str(payload.get("category") or "anomaly")
    cat_id, identity, _ = _resolve_ai_cat_identity(db, owner_id, payload)
    event = Event(
        id=event_id,
        owner_id=owner_id,
        camera_id=camera_id,
        event_type=str(payload.get("event_type") or "unknown_event"),
        category=category,
        cat_id=cat_id,
        identity=identity,
        confidence=float(payload.get("confidence") or 0.0),
        start_ts_ms=int(payload.get("start_ts_ms") or payload.get("ts_ms") or now),
        end_ts_ms=int(payload.get("end_ts_ms") or payload.get("ts_ms") or now),
        weight_change_g=payload.get("weight_change_g"),
        clip_path=payload.get("clip_path")
        or (f"storage/clips/{event_id}.mp4" if category in {"eating", "drinking", "anomaly"} else None),
        meta=payload.get("meta") or {},
        created_ts_ms=now,
    )
    db.add(event)
    alert = None
    if category == "anomaly":
        level = (
            "critical" if event.event_type in {"anomaly_bowl_tipped", "anomaly_leak", "anomaly_smoke"} else "warning"
        )
        title_map = {
            "anomaly_temp_high": "室内温度异常",
            "anomaly_bowl_tipped": "疑似水盆倾倒",
            "anomaly_cat_conflict": "疑似猫冲突",
            "anomaly_leak": "漏水异常",
            "anomaly_smoke": "烟雾异常",
            "anomaly_device_offline": "设备离线",
            "zone_intrusion": "进入禁区",
            "prolonged_stay": "疑似被困",
            "abnormal_activity": "异常剧烈活动",
        }
        alert = Alert(
            owner_id=owner_id,
            event_id=event.id,
            level=level,
            title=title_map.get(event.event_type, "异常事件"),
            message=f"摄像头 {event.camera_id} 检测到 {event.event_type}，请查看监控回放",
            created_ts_ms=now,
            read=False,
        )
        db.add(alert)
    db.commit()
    db.refresh(event)
    _broadcast_event(event)
    if alert is not None:
        db.refresh(alert)
        _broadcast_alert(alert)
    return event


def _zone_weight_change(
    db: Session,
    zone: str,
    start_ts_ms: int,
    end_ts_ms: int,
    sensor_node_id: Any = None,
) -> Optional[float]:
    if zone not in {"food", "water"}:
        return None
    field = "food_g" if zone == "food" else "water_g"
    field_column = getattr(SensorReading, field)
    target_node_id = str(sensor_node_id or app_settings.sensor_node_id)
    readings = (
        db.query(SensorReading)
        .filter(
            SensorReading.node_id == target_node_id,
            SensorReading.ts_ms >= start_ts_ms,
            SensorReading.ts_ms <= end_ts_ms,
            field_column.isnot(None),
        )
        .order_by(SensorReading.ts_ms.asc())
        .all()
    )
    if not readings:
        readings = (
            db.query(SensorReading)
            .filter(
                SensorReading.ts_ms >= start_ts_ms,
                SensorReading.ts_ms <= end_ts_ms,
                field_column.isnot(None),
            )
            .order_by(SensorReading.ts_ms.asc())
            .all()
        )
    if len(readings) < 2:
        return None
    before = getattr(readings[0], field)
    after = getattr(readings[-1], field)
    if before is None or after is None:
        return None
    return round(float(after) - float(before), 1)


def _add_zone_group_member(
    db: Session,
    group: dict[str, Any],
    track_id: Any,
    activity_id: int | None,
) -> None:
    if track_id not in group["track_ids"]:
        group["track_ids"].append(track_id)
    if activity_id is not None and activity_id not in group["activity_ids"]:
        group["activity_ids"].append(activity_id)
    activity = db.get(ActivityRecord, activity_id) if activity_id is not None else None
    if activity is not None:
        activity.cat_id = None
        activity.identity = "uncertain"


def _finalize_shared_zone_event(
    db: Session,
    owner_id: int,
    camera_id: str,
    zone: str,
    group: dict[str, Any],
    ts_ms: int,
    now: int,
    payload: dict[str, Any],
) -> Optional[Event]:
    start_ts = int(group["start_ts_ms"])
    duration_s = round(max(0, ts_ms - start_ts) / 1000.0, 1)
    track_ids = list(group["track_ids"])
    shared_meta = {
        "zone": zone,
        "shared": True,
        "track_ids": track_ids,
        "duration_s": duration_s,
    }
    if zone == "forbidden":
        event_id = f"evt-{uuid.uuid4().hex[:10]}"
        event = Event(
            id=event_id,
            owner_id=owner_id,
            camera_id=camera_id,
            event_type="zone_intrusion",
            category="anomaly",
            cat_id=None,
            identity="uncertain",
            confidence=float(payload.get("confidence") or 0.7),
            start_ts_ms=start_ts,
            end_ts_ms=ts_ms,
            weight_change_g=None,
            clip_path=f"storage/clips/{event_id}.mp4",
            meta=shared_meta,
            created_ts_ms=now,
        )
        db.add(event)
        alert = Alert(
            owner_id=owner_id,
            event_id=event_id,
            level="warning",
            title="进入禁区",
            message=f"摄像头 {camera_id} 检测到多猫/共享进入禁止区域",
            created_ts_ms=now,
            read=False,
        )
        db.add(alert)
        db.commit()
        db.refresh(event)
        db.refresh(alert)
        _broadcast_event(event)
        _broadcast_alert(alert)
        return event
    if zone not in {"food", "water"}:
        return None
    weight_change = _zone_weight_change(db, zone, start_ts, ts_ms)
    if weight_change is None:
        return None
    if zone == "water" and detect_water_bowl_tipped_in_zone(weight_change, threshold_g=WATER_TIP_ZONE_DROP_G):
        event_id = f"evt-{uuid.uuid4().hex[:10]}"
        event = Event(
            id=event_id,
            owner_id=owner_id,
            camera_id=camera_id,
            event_type="anomaly_bowl_tipped",
            category="anomaly",
            cat_id=None,
            identity="uncertain",
            confidence=float(payload.get("confidence") or 0.8),
            start_ts_ms=start_ts,
            end_ts_ms=ts_ms,
            weight_change_g=weight_change,
            clip_path=f"storage/clips/{event_id}.mp4",
            meta=shared_meta,
            created_ts_ms=now,
        )
        db.add(event)
        alert = None
        alert_source = f"摄像头 {camera_id}"
        if not _alert_exists(db, "疑似水盆倾倒", ts_ms - 60_000, source=alert_source):
            alert = Alert(
                owner_id=owner_id,
                event_id=event_id,
                level="critical",
                title="疑似水盆倾倒",
                message=(f"{alert_source} 检测到多猫/共享水盆区域重量下降 {abs(weight_change)}g，疑似水盆倾倒"),
                created_ts_ms=now,
                read=False,
            )
            db.add(alert)
        db.commit()
        db.refresh(event)
        _broadcast_event(event)
        if alert is not None:
            db.refresh(alert)
            _broadcast_alert(alert)
        return event
    if not should_confirm_feeding(weight_change, threshold_g=3.0):
        return None
    category = "eating" if zone == "food" else "drinking"
    event_type = "suspected_eating" if category == "eating" else "suspected_drinking"
    event_id = f"evt-{uuid.uuid4().hex[:10]}"
    event = Event(
        id=event_id,
        owner_id=owner_id,
        camera_id=camera_id,
        event_type=event_type,
        category=category,
        cat_id=None,
        identity="uncertain",
        confidence=float(payload.get("confidence") or 0.8),
        start_ts_ms=start_ts,
        end_ts_ms=ts_ms,
        weight_change_g=weight_change,
        clip_path=f"storage/clips/{event_id}.mp4",
        meta=shared_meta,
        created_ts_ms=now,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    _broadcast_event(event)
    return event


def ingest_ai_zone(db: Session, payload: dict[str, Any]) -> Optional[Event]:
    now = _now_ms()
    camera_id = str(payload.get("camera_id") or "cam_bowls")
    camera = db.get(Camera, camera_id)
    if camera is None or camera.owner_id is None:
        return None
    owner_id = int(camera.owner_id)
    zone = str(payload.get("zone") or "food")
    state = str(payload.get("state") or "leave")
    ts_ms = int(payload.get("ts_ms") or now)
    track_id = payload.get("track_id")
    key = (camera_id, zone, track_id)

    if state == "enter":
        if key in _active_zones:
            return None
        cat_id, identity, _ = _resolve_ai_cat_identity(db, owner_id, payload)
        activity = ActivityRecord(
            owner_id=owner_id,
            camera_id=camera_id,
            zone=zone,
            cat_id=cat_id,
            identity=identity,
            track_id=None if track_id is None else str(track_id),
            enter_ts_ms=ts_ms,
            leave_ts_ms=None,
            duration_s=None,
            created_ts_ms=now,
        )
        db.add(activity)
        db.commit()
        db.refresh(activity)
        _active_zones[key] = {
            "enter_ts_ms": ts_ms,
            "cat_id": cat_id,
            "identity": identity,
            "activity_id": activity.id,
            "owner_id": owner_id,
        }
        zone_key = (camera_id, zone)
        same_zone_keys = [
            other_key
            for other_key in _active_zones
            if other_key[0] == camera_id and other_key[1] == zone and other_key != key
        ]
        group = _zone_groups.get(zone_key)
        if same_zone_keys or group is not None:
            if group is None:
                group = {
                    "start_ts_ms": min([_active_zones[other]["enter_ts_ms"] for other in same_zone_keys] + [ts_ms]),
                    "track_ids": [],
                    "activity_ids": [],
                    "owner_id": owner_id,
                }
                _zone_groups[zone_key] = group
                for other in same_zone_keys:
                    entry = _active_zones[other]
                    _add_zone_group_member(db, group, other[2], entry.get("activity_id"))
                    entry["shared"] = True
            _add_zone_group_member(db, group, track_id, activity.id)
            _active_zones[key]["shared"] = True
            db.commit()
        try:
            from ..mqtt_client import publish_message

            publish_message(
                "pet/sensor/bowls-01/cmd/sampling",
                {"ts_ms": ts_ms, "mode": "focus", "duration_s": 15},
            )
        except Exception:
            pass
        return None

    started = _active_zones.pop(key, None)
    if not started:
        return None
    enter_ts = int(started["enter_ts_ms"])
    cat_id = started.get("cat_id")
    identity = started.get("identity") or ("confirmed" if cat_id else "uncertain")
    duration_s = round(max(0, ts_ms - enter_ts) / 1000.0, 1)

    activity_id = started.get("activity_id")
    activity = db.get(ActivityRecord, activity_id) if activity_id else None
    if activity is not None:
        activity.leave_ts_ms = ts_ms
        activity.duration_s = duration_s
        db.commit()

    zone_key = (camera_id, zone)
    group = _zone_groups.get(zone_key)
    if group is not None and activity_id in group["activity_ids"]:
        remaining = [other_key for other_key in _active_zones if other_key[0] == camera_id and other_key[1] == zone]
        if remaining:
            return None
        _zone_groups.pop(zone_key, None)
        return _finalize_shared_zone_event(db, owner_id, camera_id, zone, group, ts_ms, now, payload)

    if zone == "forbidden":
        event_id = f"evt-{uuid.uuid4().hex[:10]}"
        event = Event(
            id=event_id,
            owner_id=owner_id,
            camera_id=camera_id,
            event_type="zone_intrusion",
            category="anomaly",
            cat_id=cat_id,
            identity=identity,
            confidence=float(payload.get("confidence") or 0.7),
            start_ts_ms=enter_ts,
            end_ts_ms=ts_ms,
            weight_change_g=None,
            clip_path=f"storage/clips/{event_id}.mp4",
            meta={"zone": zone, "track_id": track_id, "duration_s": duration_s},
            created_ts_ms=now,
        )
        db.add(event)
        alert = Alert(
            owner_id=owner_id,
            event_id=event_id,
            level="warning",
            title="进入禁区",
            message=f"摄像头 {camera_id} 检测到进入禁止区域",
            created_ts_ms=now,
            read=False,
        )
        db.add(alert)
        db.commit()
        db.refresh(event)
        db.refresh(alert)
        _broadcast_event(event)
        _broadcast_alert(alert)
        return event

    if zone not in {"food", "water"}:
        return None
    weight_change = _zone_weight_change(db, zone, enter_ts, ts_ms, sensor_node_id=payload.get("sensor_node_id"))
    if weight_change is None:
        return None

    if zone == "water" and detect_water_bowl_tipped_in_zone(weight_change, threshold_g=WATER_TIP_ZONE_DROP_G):
        event_id = f"evt-{uuid.uuid4().hex[:10]}"
        event = Event(
            id=event_id,
            owner_id=owner_id,
            camera_id=camera_id,
            event_type="anomaly_bowl_tipped",
            category="anomaly",
            cat_id=cat_id,
            identity=identity,
            confidence=float(payload.get("confidence") or 0.8),
            start_ts_ms=enter_ts,
            end_ts_ms=ts_ms,
            weight_change_g=weight_change,
            clip_path=f"storage/clips/{event_id}.mp4",
            meta={"zone": zone, "track_id": track_id, "duration_s": duration_s},
            created_ts_ms=now,
        )
        db.add(event)
        alert = None
        alert_source = f"摄像头 {camera_id}"
        if not _alert_exists(db, "疑似水盆倾倒", ts_ms - 60_000, source=alert_source):
            alert = Alert(
                owner_id=owner_id,
                event_id=event_id,
                level="critical",
                title="疑似水盆倾倒",
                message=f"{alert_source} 检测到水盆区域重量下降 {abs(weight_change)}g，疑似水盆倾倒",
                created_ts_ms=now,
                read=False,
            )
            db.add(alert)
        db.commit()
        db.refresh(event)
        _broadcast_event(event)
        if alert is not None:
            db.refresh(alert)
            _broadcast_alert(alert)
        return event

    if not should_confirm_feeding(weight_change, threshold_g=3.0):
        return None
    category = "eating" if zone == "food" else "drinking"
    event_id = f"evt-{uuid.uuid4().hex[:10]}"
    data = build_feeding_event(
        event_id=event_id,
        camera_id=camera_id,
        category=category,
        start_ts_ms=enter_ts,
        end_ts_ms=ts_ms,
        weight_change_g=weight_change,
        cat_id=cat_id,
        identity=identity,
        confidence=float(payload.get("confidence") or 0.8),
        meta={"zone": zone, "track_id": track_id, "duration_s": duration_s},
    )
    event = Event(
        id=data["id"],
        owner_id=owner_id,
        camera_id=data["camera_id"],
        event_type=data["event_type"],
        category=data["category"],
        cat_id=data["cat_id"] if data["cat_id"] != "unknown" else None,
        identity=data["identity"],
        confidence=data["confidence"],
        start_ts_ms=data["start_ts_ms"],
        end_ts_ms=data["end_ts_ms"],
        weight_change_g=data["weight_change_g"],
        clip_path=f"storage/clips/{event_id}.mp4",
        meta=data["meta"],
        created_ts_ms=now,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    _broadcast_event(event)
    return event


def ingest_sensor_status(
    db: Session, payload: dict[str, Any], expected_node_id: Optional[str] = None
) -> Optional[SensorNode]:
    raw_node_id = payload.get("node_id")
    if not isinstance(raw_node_id, str) or not raw_node_id:
        return None
    node_id = raw_node_id
    if expected_node_id is not None and node_id != expected_node_id:
        return None
    node = db.get(SensorNode, node_id)
    if node is None or node.owner_id is None:
        return None
    owner_id = int(node.owner_id)
    now = _now_ms()
    ts_ms = _parse_ts_ms(payload.get("ts_ms"), now)
    if ts_ms is None:
        return None
    online = bool(payload.get("online", True))
    was_online = bool(node.online)
    node.online = online
    if online and (node.last_seen_ts_ms is None or ts_ms >= node.last_seen_ts_ms):
        node.last_seen_ts_ms = ts_ms
    node.updated_ts_ms = now
    alert = None
    if not online and was_online:
        alert = Alert(
            owner_id=owner_id,
            event_id=None,
            level="warning",
            title="传感器离线",
            message=f"传感器节点 {node_id} 上报离线或连接断开",
            created_ts_ms=now,
            read=False,
        )
        db.add(alert)
    db.commit()
    db.refresh(node)
    _broadcast_sensor_state(node, owner_id)
    if alert is not None:
        db.refresh(alert)
        _broadcast_alert(alert)
    return node


def _normalize_bbox(value: Any) -> Optional[list[float]]:
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        return None
    try:
        x, y, width, height = [round(float(item), 4) for item in value]
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(item) for item in (x, y, width, height)):
        return None
    if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0 and 0.0 < width <= 1.0 and 0.0 < height <= 1.0):
        return None
    if x + width > 1.0001 or y + height > 1.0001:
        return None
    return [x, y, width, height]


def _positive_int_or_none(value: Any) -> Optional[int]:
    if value is None:
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def ingest_ai_tracking(
    db: Session,
    payload: dict[str, Any],
    camera_id: str | None = None,
) -> Optional[dict[str, Any]]:
    resolved_camera = str(payload.get("camera_id") or camera_id or "")
    if not resolved_camera:
        return None
    camera = db.get(Camera, resolved_camera)
    if camera is None or camera.owner_id is None:
        return None
    owner_id = int(camera.owner_id)
    raw_detections = payload.get("detections")
    if not isinstance(raw_detections, list):
        return None

    now = _now_ms()
    try:
        ts_ms = int(payload.get("ts_ms") or now)
    except (TypeError, ValueError):
        ts_ms = now
    frame_width = _positive_int_or_none(payload.get("frame_width"))
    frame_height = _positive_int_or_none(payload.get("frame_height"))
    cats = db.query(Cat).filter(Cat.owner_id == owner_id).order_by(Cat.id).all()

    detections: list[dict[str, Any]] = []
    for item in raw_detections:
        if not isinstance(item, dict):
            continue
        bbox = _normalize_bbox(item.get("bbox"))
        if bbox is None:
            continue
        raw_track_id = item.get("track_id")
        if raw_track_id is None or isinstance(raw_track_id, (int, str)):
            track_id = raw_track_id
        else:
            track_id = str(raw_track_id)
        try:
            confidence = float(item.get("confidence") or 0.0)
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = round(max(0.0, min(1.0, confidence)), 4)
        cat_id, identity, cat_name = _resolve_ai_cat_identity(db, owner_id, item, cats=cats)
        detections.append(
            {
                "track_id": track_id,
                "bbox": bbox,
                "cat_id": cat_id,
                "cat_name": cat_name,
                "identity": identity,
                "confidence": confidence,
            }
        )

    normalized = {
        "camera_id": resolved_camera,
        "ts_ms": ts_ms,
        "frame_width": frame_width,
        "frame_height": frame_height,
        "detections": detections,
    }
    set_latest_tracking(resolved_camera, normalized)
    manager.broadcast_sync({"type": "tracking", "data": normalized}, owner_id)
    return normalized


def ingest_device_state(db: Session, payload: dict[str, Any]) -> Optional[Device]:
    device_id = str(payload.get("device_id") or "")
    device = db.get(Device, device_id)
    if not device or device.owner_id is None:
        return None
    owner_id = int(device.owner_id)
    now = _now_ms()
    ts_ms = int(payload.get("ts_ms") or now)
    was_online = bool(device.online)
    if "online" in payload:
        device.online = bool(payload.get("online"))
    if isinstance(payload.get("state"), dict):
        device.state = dict(payload["state"])
    device.last_seen_ts_ms = ts_ms
    alert = None
    if "online" in payload and not device.online and was_online:
        alert = Alert(
            owner_id=owner_id,
            event_id=None,
            level="warning",
            title="智能设备离线",
            message=f"设备 {device.name}（{device.id}）上报离线",
            created_ts_ms=now,
            read=False,
        )
        db.add(alert)
    db.commit()
    db.refresh(device)
    if alert is not None:
        db.refresh(alert)
        _broadcast_alert(alert)
    manager.broadcast_sync(
        {"type": "device_state", "data": {"device_id": device.id, "online": device.online, "state": device.state}},
        owner_id,
    )
    return device


def _apply_feeder_feed_weight(db: Session, command: ControlCommand) -> None:
    if command.command != "feed":
        return
    device = db.get(Device, command.device_id)
    if device is None or device.device_type != "pet_feeder":
        return
    delta_g = feed_weight_delta_g(command.params)
    if delta_g <= 0:
        return
    try:
        from ..mqtt_client import publish_message

        publish_message(
            f"pet/sensor/{app_settings.sensor_node_id}/cmd/weight",
            {"ts_ms": int(command.acked_ts_ms or _now_ms()), "delta_food_g": delta_g},
        )
    except Exception:
        pass


def ingest_device_ack(db: Session, payload: dict[str, Any]) -> Optional[ControlCommand]:
    command_id = str(payload.get("command_id") or "")
    if not command_id:
        return None
    command = db.query(ControlCommand).filter(ControlCommand.command_id == command_id).first()
    if not command:
        return None
    if command.acked_ts_ms is not None and command.status in {"success", "failed"}:
        return command
    raw_status = str(payload.get("status") or "failed").strip().lower()
    status = raw_status if raw_status in {"success", "failed"} else "failed"
    command.status = status
    command.message = str(payload.get("message") or command.message or "")
    command.acked_ts_ms = int(payload.get("ts_ms") or _now_ms())
    owner_id = command.owner_id
    if status != "success":
        alert = Alert(
            owner_id=owner_id,
            event_id=None,
            level="warning",
            title="智能设备控制失败",
            message=f"设备 {command.device_id} 指令 {command.command} 执行失败：{command.message}",
            created_ts_ms=int(time.time() * 1000),
            read=False,
        )
        db.add(alert)
    else:
        alert = None
    db.commit()
    db.refresh(command)
    if alert is not None:
        db.refresh(alert)
        _broadcast_alert(alert)
    if command.status == "success":
        _apply_feeder_feed_weight(db, command)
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
        owner_id,
    )
    return command
