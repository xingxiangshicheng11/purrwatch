import time
from datetime import datetime

from sqlalchemy.orm import Session

from .config import settings
from .models import (
    Alert,
    AutoRule,
    Camera,
    Cat,
    ControlCommand,
    Device,
    DeviceAuthorization,
    DeviceLimit,
    Event,
    Recording,
    ROIConfig,
    SensorNode,
    SensorReading,
)
from .services.settings_manager import ensure_default_settings


def _now_ms() -> int:
    return int(time.time() * 1000)


def _ensure_extended_defaults(db: Session, now: int) -> None:
    ensure_default_settings(db, now)
    if db.get(SensorNode, "bowls-01") is None:
        db.add(
            SensorNode(
                node_id="bowls-01",
                online=True,
                last_seen_ts_ms=now,
                sampling_mode="normal",
                updated_ts_ms=now,
            )
        )
    default_rois = {
        "cam_bowls": {
            "food": [0.1, 0.45, 0.35, 0.4],
            "water": [0.55, 0.45, 0.35, 0.4],
            "forbidden": [],
        },
        "cam_living": {"food": [], "water": [], "forbidden": []},
    }
    for camera_id, zones in default_rois.items():
        if db.get(ROIConfig, camera_id) is None:
            db.add(ROIConfig(camera_id=camera_id, zones=zones, updated_ts_ms=now))
    if db.get(DeviceLimit, "feeder_01") is None:
        db.add(
            DeviceLimit(
                device_id="feeder_01",
                daily_operation_limit=5,
                single_feed_limit=1.0,
                updated_ts_ms=now,
            )
        )
    if db.get(Device, "dispenser_01") is None:
        db.add(
            Device(
                id="dispenser_01",
                name="智能饮水机",
                device_type="water_fountain",
                online=True,
                state={"power": "on", "last_dispense_ml": 0},
                last_seen_ts_ms=now,
                created_ts_ms=now,
            )
        )
    if db.get(DeviceAuthorization, "dispenser_01") is None:
        db.add(DeviceAuthorization(device_id="dispenser_01", authorized=False, updated_ts_ms=now))


def seed_demo_data(db: Session) -> None:
    now = _now_ms()
    if db.query(Camera).count() > 0:
        _ensure_extended_defaults(db, now)
        db.commit()
        return

    cats = [
        Cat(name="猫A", breed="橘猫", age=2, weight_kg=4.5, reference_images=[], created_ts_ms=now),
        Cat(name="猫B", breed="奶牛猫", age=3, weight_kg=4.1, reference_images=[], created_ts_ms=now),
        Cat(name="猫C", breed="三花猫", age=1, weight_kg=3.2, reference_images=[], created_ts_ms=now),
    ]
    db.add_all(cats)

    cameras = [
        Camera(
            id="cam_bowls",
            name="食盆水盆区",
            location="餐厅食盆水盆附近",
            rtsp_url="rtsp://192.168.1.64:554/Streaming/Channels/101",
            hls_url=f"{settings.media_hls_base}/cam_bowls/index.m3u8",
            status="online",
            created_ts_ms=now,
        ),
        Camera(
            id="cam_living",
            name="客厅活动区",
            location="客厅",
            rtsp_url="rtsp://192.168.1.65:554/Streaming/Channels/101",
            hls_url=f"{settings.media_hls_base}/cam_living/index.m3u8",
            status="offline",
            created_ts_ms=now,
        ),
    ]
    db.add_all(cameras)

    devices = [
        Device(
            id="ac_living",
            name="客厅空调",
            device_type="ac",
            online=True,
            state={"power": "off", "target_temp_c": 26},
            last_seen_ts_ms=now,
            created_ts_ms=now,
        ),
        Device(
            id="fan_living",
            name="客厅风扇",
            device_type="fan",
            online=True,
            state={"power": "off"},
            last_seen_ts_ms=now,
            created_ts_ms=now,
        ),
        Device(
            id="humidifier_living",
            name="加湿器",
            device_type="humidifier",
            online=False,
            state={"power": "off"},
            last_seen_ts_ms=now,
            created_ts_ms=now,
        ),
        Device(
            id="feeder_01",
            name="智能出粮器",
            device_type="pet_feeder",
            online=True,
            state={"power": "on", "last_feed_portions": 0},
            last_seen_ts_ms=now,
            created_ts_ms=now,
        ),
    ]
    db.add_all(devices)
    db.add_all(
        [
            DeviceAuthorization(device_id="ac_living", authorized=True, updated_ts_ms=now),
            DeviceAuthorization(device_id="fan_living", authorized=False, updated_ts_ms=now),
            DeviceAuthorization(device_id="humidifier_living", authorized=False, updated_ts_ms=now),
            DeviceAuthorization(device_id="feeder_01", authorized=False, updated_ts_ms=now),
        ]
    )

    readings = []
    for i in range(24):
        ts = now - (23 - i) * 3600 * 1000
        food = 400.0 - i * 3.2
        water = 1300.0 - i * 4.0
        temp = 23.8 + (i % 12) * 0.25
        humidity = 48.0 + (i % 7) * 1.5
        readings.append(
            SensorReading(
                node_id="bowls-01",
                ts_ms=ts,
                food_g=round(food, 1),
                water_g=round(water, 1),
                temp_c=round(temp, 1),
                humidity=round(humidity, 1),
                sampling_mode="normal",
            )
        )
    db.add_all(readings)

    def make_event(
        event_id: str,
        camera_id: str,
        event_type: str,
        category: str,
        start_offset_min: int,
        duration_min: int,
        cat_id: str | None,
        identity: str,
        confidence: float,
        weight_change_g: float | None,
        clip: str | None,
        meta: dict,
    ) -> Event:
        start = now - start_offset_min * 60 * 1000
        end = start + duration_min * 60 * 1000
        return Event(
            id=event_id,
            camera_id=camera_id,
            event_type=event_type,
            category=category,
            cat_id=cat_id,
            identity=identity,
            confidence=confidence,
            start_ts_ms=start,
            end_ts_ms=end,
            weight_change_g=weight_change_g,
            clip_path=clip,
            meta=meta,
            created_ts_ms=now,
        )

    events = [
        make_event(
            "evt-demo-0001",
            "cam_bowls",
            "suspected_eating",
            "eating",
            8,
            4,
            "cat_a",
            "confirmed",
            0.86,
            -18.0,
            "storage/clips/evt-demo-0001.mp4",
            {"zone": "food", "duration_s": 240},
        ),
        make_event(
            "evt-demo-0002",
            "cam_bowls",
            "suspected_drinking",
            "drinking",
            26,
            2,
            "cat_b",
            "confirmed",
            0.81,
            -32.0,
            "storage/clips/evt-demo-0002.mp4",
            {"zone": "water", "duration_s": 120},
        ),
        make_event(
            "evt-demo-0003",
            "cam_bowls",
            "suspected_eating",
            "eating",
            58,
            3,
            "unknown",
            "uncertain",
            0.42,
            -9.0,
            "storage/clips/evt-demo-0003.mp4",
            {"zone": "food", "duration_s": 180},
        ),
        make_event(
            "evt-demo-0004",
            "cam_living",
            "anomaly_temp_high",
            "anomaly",
            41,
            1,
            None,
            "uncertain",
            0.95,
            None,
            None,
            {"threshold_c": 30.0},
        ),
        make_event(
            "evt-demo-0005",
            "cam_bowls",
            "anomaly_bowl_tipped",
            "anomaly",
            74,
            1,
            None,
            "uncertain",
            0.78,
            -420.0,
            "storage/clips/evt-demo-0005.mp4",
            {"zone": "water"},
        ),
        make_event(
            "evt-demo-0006",
            "cam_living",
            "anomaly_cat_conflict",
            "anomaly",
            110,
            2,
            None,
            "uncertain",
            0.66,
            None,
            "storage/clips/evt-demo-0006.mp4",
            {"cats_near": 2},
        ),
    ]
    db.add_all(events)

    today = datetime.fromtimestamp(now / 1000).strftime("%Y-%m-%d")
    recordings = []
    for cam_id in ("cam_bowls", "cam_living"):
        for i in range(5):
            end = now - i * 120 * 1000
            start = end - 120 * 1000
            recordings.append(
                Recording(
                    camera_id=cam_id,
                    file_path=f"storage/recordings/{cam_id}/{today}/{cam_id}_{i + 1}.mp4",
                    start_ts_ms=start,
                    end_ts_ms=end,
                    size_mb=12.5,
                    status="ready",
                )
            )
    db.add_all(recordings)

    alerts = [
        Alert(
            event_id="evt-demo-0004",
            level="warning",
            title="室内温度过高",
            message="检测到客厅温度超过设定范围，请查看现场情况",
            created_ts_ms=now - 40 * 60 * 1000,
            read=False,
        ),
        Alert(
            event_id="evt-demo-0005",
            level="critical",
            title="疑似水盆倾倒",
            message="水盆重量突然下降，建议查看回放片段",
            created_ts_ms=now - 73 * 60 * 1000,
            read=False,
        ),
        Alert(
            event_id="evt-demo-0001",
            level="info",
            title="猫A疑似进食",
            message="8 分钟前检测到猫A在食盆区域活动，重量减少 18g",
            created_ts_ms=now - 7 * 60 * 1000,
            read=True,
        ),
    ]
    db.add_all(alerts)

    rules = [
        AutoRule(
            device_id="ac_living",
            description="室内温度高于 30℃ 自动开启空调",
            condition={"metric": "temp_c", "operator": ">=", "value": 30, "action": "turn_on"},
            enabled=True,
            created_ts_ms=now,
        ),
        AutoRule(
            device_id="fan_living",
            description="室内温度高于 28℃ 自动开启风扇",
            condition={"metric": "temp_c", "operator": ">=", "value": 28, "action": "turn_on"},
            enabled=False,
            created_ts_ms=now,
        ),
    ]
    db.add_all(rules)

    db.add(
        ControlCommand(
            command_id="cmd-demo-0001",
            device_id="ac_living",
            command="turn_off",
            params={},
            status="success",
            message="demo command applied",
            issued_ts_ms=now - 20 * 60 * 1000,
            acked_ts_ms=now - 20 * 60 * 1000 + 350,
        )
    )

    _ensure_extended_defaults(db, now)
    db.commit()
