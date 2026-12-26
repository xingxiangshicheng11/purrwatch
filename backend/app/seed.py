import time

from sqlalchemy.orm import Session

from .config import settings
from .models import (
    ActivityRecord,
    Alert,
    AppSetting,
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
    User,
)
from .services.auth import hash_password
from .services.settings_manager import DEFAULT_SETTINGS, ensure_default_settings

DEMO_USERNAME = "demo"
DEMO_PASSWORD = "demo123456"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _scan_real_recordings(owner_id: int) -> list[Recording]:
    """扫 storage/recordings/{camera}/{date}/，按 segments.csv 的起止时间登记真实分段。

    segments.csv 由 scripts/media_pipeline.py 落盘，每行 `文件名,start_ts_ms,end_ts_ms`，
    `#` 开头的是每轮录制的时间戳头。文件找不到或行不合法就跳过，宁缺勿造。
    """
    root = settings.storage_dir / "recordings"
    if not root.is_dir():
        return []
    records: list[Recording] = []
    for camera_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        for day_dir in sorted(p for p in camera_dir.iterdir() if p.is_dir()):
            csv_path = day_dir / "segments.csv"
            if not csv_path.is_file():
                continue
            for raw in csv_path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                parts = line.split(",")
                if len(parts) != 3:
                    continue
                name, start_s, end_s = (part.strip() for part in parts)
                file_path = day_dir / name
                if not file_path.is_file():
                    continue
                try:
                    start_ms, end_ms = int(start_s), int(end_s)
                except ValueError:
                    continue
                records.append(
                    Recording(
                        owner_id=owner_id,
                        camera_id=camera_dir.name,
                        # 与 media_pipeline.py 入库格式保持一致（storage/recordings/...）
                        file_path=f"{settings.storage_dir.name}/"
                        f"{file_path.relative_to(settings.storage_dir).as_posix()}",
                        start_ts_ms=start_ms,
                        end_ts_ms=end_ms,
                        size_mb=round(file_path.stat().st_size / 1024 / 1024, 2),
                        status="ready",
                    )
                )
    return records


def _ensure_demo_user(db: Session, now: int) -> User:
    user = db.query(User).filter(User.username == DEMO_USERNAME).first()
    if user is None:
        user = User(
            username=DEMO_USERNAME,
            password_hash=hash_password(DEMO_PASSWORD),
            role="user",
            created_ts_ms=now,
        )
        db.add(user)
        db.flush()
    return user


def _backfill_owner_ids(db: Session, owner_id: int) -> None:
    for model in (
        Cat,
        Camera,
        Device,
        SensorNode,
        SensorReading,
        Event,
        ActivityRecord,
        Recording,
        Alert,
        ControlCommand,
        AutoRule,
        ROIConfig,
    ):
        db.query(model).filter(model.owner_id.is_(None)).update({model.owner_id: owner_id}, synchronize_session=False)
    legacy_settings = db.get(AppSetting, "system")
    user_key = f"user:{owner_id}"
    if legacy_settings is not None and db.get(AppSetting, user_key) is None:
        value = legacy_settings.value if isinstance(legacy_settings.value, dict) else dict(DEFAULT_SETTINGS)
        db.add(AppSetting(key=user_key, value=value, updated_ts_ms=legacy_settings.updated_ts_ms))


def _ensure_extended_defaults(db: Session, now: int, owner_id: int) -> None:
    ensure_default_settings(db, now, user_id=owner_id)
    node = db.get(SensorNode, "bowls-01")
    if node is None:
        db.add(
            SensorNode(
                node_id="bowls-01",
                owner_id=owner_id,
                name="食盆水盆称重节点",
                location="餐厅食盆水盆附近",
                online=True,
                last_seen_ts_ms=now,
                sampling_mode="normal",
                updated_ts_ms=now,
            )
        )
    elif node.owner_id is None:
        node.owner_id = owner_id
    default_rois = {
        "cam_bowls": {
            "food": [0.1, 0.45, 0.35, 0.4],
            "water": [0.55, 0.45, 0.35, 0.4],
            "forbidden": [],
        },
        "cam_living": {"food": [], "water": [], "forbidden": []},
    }
    for camera_id, zones in default_rois.items():
        row = db.get(ROIConfig, camera_id)
        if row is None:
            db.add(ROIConfig(camera_id=camera_id, owner_id=owner_id, zones=zones, updated_ts_ms=now))
        elif row.owner_id is None:
            row.owner_id = owner_id
    bowls_node = db.get(SensorNode, "bowls-01")
    if bowls_node is not None:
        if bowls_node.name is None:
            bowls_node.name = "食盆水盆称重节点"
        if bowls_node.location is None:
            bowls_node.location = "餐厅食盆水盆附近"
    for camera_id, location in (("cam_bowls", "餐厅食盆水盆附近"), ("cam_living", "客厅")):
        camera = db.get(Camera, camera_id)
        if camera is not None and camera.last_seen_ts_ms is None and camera.status == "online":
            camera.last_seen_ts_ms = now
    if db.get(DeviceLimit, "feeder_01") is None:
        db.add(
            DeviceLimit(
                device_id="feeder_01",
                daily_operation_limit=5,
                single_feed_limit=1.0,
                updated_ts_ms=now,
            )
        )


def seed_demo_data(db: Session) -> None:
    now = _now_ms()
    demo_user = _ensure_demo_user(db, now)
    owner_id = demo_user.id
    if db.query(Camera).count() > 0:
        _backfill_owner_ids(db, owner_id)
        _ensure_extended_defaults(db, now, owner_id)
        db.commit()
        return

    cats = [
        Cat(owner_id=owner_id, name="猫A", breed="橘猫", age=2, weight_kg=4.5, reference_images=[], created_ts_ms=now),
        Cat(
            owner_id=owner_id, name="猫B", breed="奶牛猫", age=3, weight_kg=4.1, reference_images=[], created_ts_ms=now
        ),
        Cat(
            owner_id=owner_id, name="猫C", breed="三花猫", age=1, weight_kg=3.2, reference_images=[], created_ts_ms=now
        ),
    ]
    db.add_all(cats)

    cameras = [
        Camera(
            id="cam_bowls",
            owner_id=owner_id,
            name="食盆水盆区",
            location="餐厅食盆水盆附近",
            rtsp_url="rtsp://192.168.1.64:554/Streaming/Channels/101",
            hls_url=f"{settings.media_hls_base}/cam_bowls/index.m3u8",
            status="online",
            last_seen_ts_ms=now,
            created_ts_ms=now,
        ),
        Camera(
            id="cam_living",
            owner_id=owner_id,
            name="客厅活动区",
            location="客厅",
            rtsp_url="rtsp://192.168.1.65:554/Streaming/Channels/101",
            hls_url=f"{settings.media_hls_base}/cam_living/index.m3u8",
            status="offline",
            last_seen_ts_ms=None,
            created_ts_ms=now,
        ),
    ]
    db.add_all(cameras)

    devices = [
        Device(
            id="ac_living",
            owner_id=owner_id,
            name="客厅空调",
            device_type="ac",
            room="客厅",
            brand="Demo",
            model="AC-01",
            online=True,
            state={"power": "off", "target_temp_c": 26},
            last_seen_ts_ms=now,
            created_ts_ms=now,
        ),
        Device(
            id="fan_living",
            owner_id=owner_id,
            name="客厅风扇",
            device_type="fan",
            room="客厅",
            brand="Demo",
            model="FAN-01",
            online=True,
            state={"power": "off"},
            last_seen_ts_ms=now,
            created_ts_ms=now,
        ),
        Device(
            id="humidifier_living",
            owner_id=owner_id,
            name="加湿器",
            device_type="humidifier",
            room="客厅",
            brand="Demo",
            model="HUM-01",
            online=False,
            state={"power": "off"},
            last_seen_ts_ms=now,
            created_ts_ms=now,
        ),
        Device(
            id="feeder_01",
            owner_id=owner_id,
            name="智能出粮器",
            device_type="pet_feeder",
            room="餐厅",
            brand="Demo",
            model="FEEDER-01",
            online=True,
            state={"power": "on", "last_feed_portions": 0},
            last_seen_ts_ms=now,
            created_ts_ms=now,
        ),
        Device(
            id="dispenser_01",
            owner_id=owner_id,
            name="智能饮水机",
            device_type="water_fountain",
            room="餐厅",
            brand="Demo",
            model="DISPENSER-01",
            online=True,
            state={"power": "on", "last_dispense_ml": 0},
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
            DeviceAuthorization(device_id="dispenser_01", authorized=False, updated_ts_ms=now),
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
                owner_id=owner_id,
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
            owner_id=owner_id,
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
            None,
            "uncertain",
            0.86,
            -18.0,
            "storage/clips/evt-demo-0001.mp4",
            {"zone": "food", "duration_s": 240, "track_id": 1},
        ),
        make_event(
            "evt-demo-0002",
            "cam_bowls",
            "suspected_drinking",
            "drinking",
            26,
            2,
            None,
            "uncertain",
            0.81,
            -32.0,
            "storage/clips/evt-demo-0002.mp4",
            {"zone": "water", "duration_s": 120, "track_id": 2},
        ),
        make_event(
            "evt-demo-0003",
            "cam_bowls",
            "suspected_eating",
            "eating",
            58,
            3,
            None,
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

    # 录像不再造数据：只把 storage/recordings 下真实落盘的分段登记进来（见 _scan_real_recordings）。
    # 之前这里给两路摄像头各插 5 条 {cam}_1..5.mp4 假记录，文件并不存在，回放页会多出 10 条点不开的条目。
    known_paths = {path for (path,) in db.query(Recording.file_path).filter(Recording.owner_id == owner_id).all()}
    new_recordings = [record for record in _scan_real_recordings(owner_id) if record.file_path not in known_paths]
    db.add_all(new_recordings)

    alerts = [
        Alert(
            owner_id=owner_id,
            event_id="evt-demo-0004",
            level="warning",
            title="室内温度过高",
            message="检测到客厅温度超过设定范围，请查看现场情况",
            created_ts_ms=now - 40 * 60 * 1000,
            read=False,
        ),
        Alert(
            owner_id=owner_id,
            event_id="evt-demo-0005",
            level="critical",
            title="疑似水盆倾倒",
            message="水盆重量突然下降，建议查看回放片段",
            created_ts_ms=now - 73 * 60 * 1000,
            read=False,
        ),
        Alert(
            owner_id=owner_id,
            event_id="evt-demo-0001",
            level="info",
            title="疑似进食",
            message="8 分钟前检测到食盆区域有猫活动，重量减少 18g（不区分个体身份）",
            created_ts_ms=now - 7 * 60 * 1000,
            read=True,
        ),
    ]
    db.add_all(alerts)

    rules = [
        AutoRule(
            owner_id=owner_id,
            device_id="ac_living",
            description="室内温度高于 30℃ 自动开启空调",
            condition={"metric": "temp_c", "operator": ">=", "value": 30, "action": "turn_on"},
            enabled=True,
            created_ts_ms=now,
        ),
        AutoRule(
            owner_id=owner_id,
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
            owner_id=owner_id,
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

    _ensure_extended_defaults(db, now, owner_id)
    db.commit()
