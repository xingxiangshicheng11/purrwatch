from sqlalchemy import JSON, Boolean, Column, Float, Integer, String, Text

from .database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    display_name = Column(String(64), nullable=True)
    avatar_data_url = Column(Text, nullable=True)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(16), default="user", nullable=False)
    token_version = Column(Integer, nullable=False, default=0)
    created_ts_ms = Column(Integer, nullable=False)


class Cat(Base):
    __tablename__ = "cats"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, nullable=True, index=True)
    name = Column(String(64), nullable=False)
    breed = Column(String(64), nullable=True)
    age = Column(Integer, nullable=True)
    weight_kg = Column(Float, nullable=True)
    gender = Column(String(32), nullable=True)
    tag = Column(String(128), nullable=True)
    reference_images = Column(JSON, default=list)
    created_ts_ms = Column(Integer, nullable=False)


class Camera(Base):
    __tablename__ = "cameras"

    id = Column(String(64), primary_key=True)
    owner_id = Column(Integer, nullable=True, index=True)
    name = Column(String(128), nullable=False)
    location = Column(String(128), nullable=True)
    rtsp_url = Column(String(512), nullable=True)
    hls_url = Column(String(512), nullable=True)
    status = Column(String(16), default="online")
    last_seen_ts_ms = Column(Integer, nullable=True)
    created_ts_ms = Column(Integer, nullable=False)


class Device(Base):
    __tablename__ = "devices"

    id = Column(String(64), primary_key=True)
    owner_id = Column(Integer, nullable=True, index=True)
    name = Column(String(128), nullable=False)
    device_type = Column(String(64), nullable=False)
    room = Column(String(64), nullable=True)
    brand = Column(String(64), nullable=True)
    model = Column(String(64), nullable=True)
    online = Column(Boolean, default=True)
    state = Column(JSON, default=dict)
    last_seen_ts_ms = Column(Integer, nullable=True)
    manual_override_ts_ms = Column(Integer, nullable=True)
    created_ts_ms = Column(Integer, nullable=False)


class DeviceAuthorization(Base):
    __tablename__ = "device_authorizations"

    device_id = Column(String(64), primary_key=True)
    authorized = Column(Boolean, default=False)
    updated_ts_ms = Column(Integer, nullable=False)


class DeviceLimit(Base):
    __tablename__ = "device_limits"

    device_id = Column(String(64), primary_key=True)
    daily_operation_limit = Column(Integer, nullable=True)
    single_feed_limit = Column(Float, nullable=True)
    updated_ts_ms = Column(Integer, nullable=False)


class AutoRule(Base):
    __tablename__ = "auto_rules"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, nullable=True, index=True)
    device_id = Column(String(64), nullable=False)
    description = Column(String(256), nullable=False)
    condition = Column(JSON, default=dict)
    enabled = Column(Boolean, default=False)
    created_ts_ms = Column(Integer, nullable=False)


class ControlCommand(Base):
    __tablename__ = "control_commands"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, nullable=True, index=True)
    command_id = Column(String(64), nullable=False)
    device_id = Column(String(64), nullable=False)
    command = Column(String(64), nullable=False)
    params = Column(JSON, default=dict)
    status = Column(String(16), default="success")
    message = Column(String(256), default="ok")
    issued_ts_ms = Column(Integer, nullable=False)
    acked_ts_ms = Column(Integer, nullable=True)


class SensorNode(Base):
    __tablename__ = "sensor_nodes"

    node_id = Column(String(64), primary_key=True)
    owner_id = Column(Integer, nullable=True, index=True)
    name = Column(String(128), nullable=True)
    location = Column(String(128), nullable=True)
    online = Column(Boolean, default=True)
    last_seen_ts_ms = Column(Integer, nullable=True)
    sampling_mode = Column(String(16), default="normal")
    updated_ts_ms = Column(Integer, nullable=False)


class SensorReading(Base):
    __tablename__ = "sensor_readings"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, nullable=True, index=True)
    node_id = Column(String(64), nullable=False)
    ts_ms = Column(Integer, nullable=False, index=True)
    food_g = Column(Float, nullable=True)
    water_g = Column(Float, nullable=True)
    temp_c = Column(Float, nullable=True)
    humidity = Column(Float, nullable=True)
    illuminance = Column(Float, nullable=True)
    pir_motion = Column(Boolean, nullable=True)
    smoke_mv = Column(Float, nullable=True)
    smoke_alarm = Column(Boolean, nullable=True)
    sampling_mode = Column(String(16), default="normal")


class Event(Base):
    __tablename__ = "events"

    id = Column(String(64), primary_key=True)
    owner_id = Column(Integer, nullable=True, index=True)
    camera_id = Column(String(64), nullable=False)
    event_type = Column(String(64), nullable=False)
    category = Column(String(32), nullable=False)
    cat_id = Column(String(64), nullable=True)
    identity = Column(String(16), default="confirmed")
    confidence = Column(Float, default=0.0)
    start_ts_ms = Column(Integer, nullable=False)
    end_ts_ms = Column(Integer, nullable=False)
    weight_change_g = Column(Float, nullable=True)
    clip_path = Column(String(512), nullable=True)
    meta = Column(JSON, default=dict)
    created_ts_ms = Column(Integer, nullable=False)


class Recording(Base):
    __tablename__ = "recordings"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, nullable=True, index=True)
    camera_id = Column(String(64), nullable=False)
    file_path = Column(String(512), nullable=False)
    start_ts_ms = Column(Integer, nullable=False)
    end_ts_ms = Column(Integer, nullable=False)
    size_mb = Column(Float, nullable=True)
    status = Column(String(16), default="ready")


class ActivityRecord(Base):
    __tablename__ = "activity_records"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, nullable=True, index=True)
    camera_id = Column(String(64), nullable=False)
    zone = Column(String(32), nullable=False)
    cat_id = Column(String(64), nullable=True)
    identity = Column(String(16), default="uncertain")
    track_id = Column(String(64), nullable=True)
    enter_ts_ms = Column(Integer, nullable=False, index=True)
    leave_ts_ms = Column(Integer, nullable=True)
    duration_s = Column(Float, nullable=True)
    created_ts_ms = Column(Integer, nullable=False)


class PirActivityRecord(Base):
    __tablename__ = "pir_activity_records"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, nullable=True, index=True)
    node_id = Column(String(64), nullable=False, index=True)
    start_ts_ms = Column(Integer, nullable=False, index=True)
    end_ts_ms = Column(Integer, nullable=True)
    last_true_ts_ms = Column(Integer, nullable=False)
    duration_s = Column(Float, nullable=True)
    alert_id = Column(Integer, nullable=True)
    created_ts_ms = Column(Integer, nullable=False)
    updated_ts_ms = Column(Integer, nullable=False)


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    owner_id = Column(Integer, nullable=True, index=True)
    event_id = Column(String(64), nullable=True)
    level = Column(String(16), default="warning")
    title = Column(String(128), nullable=False)
    message = Column(Text, nullable=True)
    created_ts_ms = Column(Integer, nullable=False)
    read = Column(Boolean, default=False)


class AppSetting(Base):
    __tablename__ = "app_settings"

    key = Column(String(64), primary_key=True)
    value = Column(JSON, default=dict)
    updated_ts_ms = Column(Integer, nullable=False)


class CareItemState(Base):
    __tablename__ = "care_item_states"

    owner_id = Column(Integer, primary_key=True)
    item_key = Column(String(128), primary_key=True)
    done = Column(Boolean, default=False, nullable=False)
    updated_ts_ms = Column(Integer, nullable=False)


class ROIConfig(Base):
    __tablename__ = "roi_configs"

    camera_id = Column(String(64), primary_key=True)
    owner_id = Column(Integer, nullable=True, index=True)
    zones = Column(JSON, default=dict)
    updated_ts_ms = Column(Integer, nullable=False)
