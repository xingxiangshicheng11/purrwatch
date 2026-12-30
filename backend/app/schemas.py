from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HealthOut(BaseModel):
    status: str
    service: str
    version: str


class UserOut(ORMModel):
    id: int
    username: str
    display_name: Optional[str] = None
    avatar_data_url: Optional[str] = None
    role: str
    created_ts_ms: int


class UserProfileUpdate(BaseModel):
    display_name: Optional[str] = Field(default=None, min_length=2, max_length=16)
    avatar_data_url: Optional[str] = Field(default=None, max_length=400_000)


class CareUpdate(BaseModel):
    done: bool


class AuthRegister(BaseModel):
    username: str = Field(min_length=2, max_length=32, pattern=r"^[A-Za-z0-9_.\-\u4e00-\u9fff]+$")
    password: str = Field(min_length=6, max_length=128)


class AuthLogin(BaseModel):
    username: str = Field(min_length=2, max_length=32)
    password: str = Field(min_length=1, max_length=128)


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


class PasswordChangeOut(BaseModel):
    status: str = "ok"


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class CameraOut(ORMModel):
    id: str
    name: str
    location: Optional[str] = None
    rtsp_url: Optional[str] = None
    hls_url: Optional[str] = None
    status: str
    last_seen_ts_ms: Optional[int] = None
    created_ts_ms: int


class CameraCreate(BaseModel):
    id: Optional[str] = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=128)
    location: Optional[str] = Field(default=None, max_length=128)
    rtsp_url: Optional[str] = Field(default=None, max_length=512)
    hls_url: Optional[str] = Field(default=None, max_length=512)


class CameraUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    location: Optional[str] = Field(default=None, max_length=128)
    rtsp_url: Optional[str] = Field(default=None, max_length=512)
    hls_url: Optional[str] = Field(default=None, max_length=512)


class CameraHeartbeat(BaseModel):
    online: bool = True
    ts_ms: Optional[int] = Field(default=None, ge=0)


class SensorNodeCreate(BaseModel):
    node_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    name: Optional[str] = Field(default=None, max_length=128)
    location: Optional[str] = Field(default=None, max_length=128)


class SensorNodeUpdate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=128)
    location: Optional[str] = Field(default=None, max_length=128)


class SensorNodeOut(ORMModel):
    node_id: str
    name: Optional[str] = None
    location: Optional[str] = None
    online: bool
    last_seen_ts_ms: Optional[int] = None
    sampling_mode: str
    updated_ts_ms: int


class CatCreate(BaseModel):
    name: str
    breed: Optional[str] = None
    age: Optional[int] = None
    weight_kg: Optional[float] = None
    gender: Optional[str] = None
    tag: Optional[str] = None
    reference_images: list[str] = Field(default_factory=list)


class CatUpdate(BaseModel):
    name: Optional[str] = None
    breed: Optional[str] = None
    age: Optional[int] = None
    weight_kg: Optional[float] = None
    gender: Optional[str] = None
    tag: Optional[str] = None
    reference_images: Optional[list[str]] = None


class CatOut(ORMModel):
    id: int
    name: str
    breed: Optional[str] = None
    age: Optional[int] = None
    weight_kg: Optional[float] = None
    gender: Optional[str] = None
    tag: Optional[str] = None
    reference_images: list[str] = Field(default_factory=list)
    created_ts_ms: int


class EventOut(ORMModel):
    id: str
    camera_id: str
    event_type: str
    category: str
    cat_id: Optional[str] = None
    identity: str
    confidence: float
    start_ts_ms: int
    end_ts_ms: int
    weight_change_g: Optional[float] = None
    clip_path: Optional[str] = None
    clip_available: bool = False
    snapshot_available: bool = False
    meta: dict[str, Any] = Field(default_factory=dict)
    created_ts_ms: int


class TelemetryOut(ORMModel):
    id: int
    node_id: str
    ts_ms: int
    food_g: Optional[float] = None
    water_g: Optional[float] = None
    temp_c: Optional[float] = None
    humidity: Optional[float] = None
    illuminance: Optional[float] = None
    pir_motion: Optional[bool] = None
    smoke_mv: Optional[float] = None
    smoke_alarm: Optional[bool] = None
    sampling_mode: str


class TrackingDetectionOut(BaseModel):
    track_id: Optional[int | str] = None
    bbox: list[float] = Field(min_length=4, max_length=4)
    cat_id: Optional[str] = None
    cat_name: Optional[str] = None
    identity: str = "uncertain"
    confidence: float = 0.0


class CameraTrackingOut(BaseModel):
    camera_id: str
    ts_ms: Optional[int] = None
    frame_width: Optional[int] = None
    frame_height: Optional[int] = None
    detections: list[TrackingDetectionOut] = Field(default_factory=list)
    stale: bool = False


class ActivityRecordOut(ORMModel):
    id: int
    camera_id: str
    zone: str
    cat_id: Optional[str] = None
    identity: str
    track_id: Optional[str] = None
    enter_ts_ms: int
    leave_ts_ms: Optional[int] = None
    duration_s: Optional[float] = None
    created_ts_ms: int


class ActivityBucketOut(BaseModel):
    bucket_start_ts_ms: int
    bucket_end_ts_ms: int
    count: int
    total_duration_s: float
    counts_by_zone: dict[str, int] = Field(default_factory=dict)
    counts_by_cat: dict[str, int] = Field(default_factory=dict)


class ActivitySummaryOut(BaseModel):
    from_ts_ms: int
    to_ts_ms: int
    bucket: str
    total_count: int
    total_duration_s: float
    counts_by_zone: dict[str, int] = Field(default_factory=dict)
    counts_by_cat: dict[str, int] = Field(default_factory=dict)
    buckets: list[ActivityBucketOut] = Field(default_factory=list)


class RecordingOut(ORMModel):
    id: int
    camera_id: str
    file_path: str
    start_ts_ms: int
    end_ts_ms: int
    size_mb: Optional[float] = None
    status: str
    available: bool = False
    play_url: Optional[str] = None


class RecordingCreate(BaseModel):
    camera_id: str
    file_path: str
    start_ts_ms: int = Field(ge=0)
    end_ts_ms: int = Field(ge=0)
    size_mb: Optional[float] = Field(default=None, ge=0)
    status: Literal["ready", "recording"] = "ready"


class DeviceOut(BaseModel):
    id: str
    name: str
    device_type: str
    room: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    online: bool
    state: dict[str, Any] = Field(default_factory=dict)
    authorized: bool = False
    created_ts_ms: int


class DeviceCreate(BaseModel):
    id: Optional[str] = Field(default=None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=128)
    device_type: str = Field(min_length=1, max_length=64)
    room: Optional[str] = Field(default=None, max_length=64)
    brand: Optional[str] = Field(default=None, max_length=64)
    model: Optional[str] = Field(default=None, max_length=64)
    online: bool = False
    state: dict[str, Any] = Field(default_factory=dict)
    authorized: bool = False


class DeviceUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    device_type: Optional[str] = Field(default=None, min_length=1, max_length=64)
    room: Optional[str] = Field(default=None, max_length=64)
    brand: Optional[str] = Field(default=None, max_length=64)
    model: Optional[str] = Field(default=None, max_length=64)
    online: Optional[bool] = None
    state: Optional[dict[str, Any]] = None


class AuthorizationUpdate(BaseModel):
    authorized: bool


class CommandRequest(BaseModel):
    command: str
    params: dict[str, Any] = Field(default_factory=dict)


class CommandOut(ORMModel):
    id: int
    command_id: str
    device_id: str
    command: str
    params: dict[str, Any] = Field(default_factory=dict)
    status: str
    message: Optional[str] = None
    issued_ts_ms: int
    acked_ts_ms: Optional[int] = None


class PirActivityRecordOut(ORMModel):
    id: int
    node_id: str
    start_ts_ms: int
    end_ts_ms: Optional[int] = None
    last_true_ts_ms: int
    duration_s: Optional[float] = None
    alert_id: Optional[int] = None
    created_ts_ms: int
    updated_ts_ms: int


class AlertOut(ORMModel):
    id: int
    event_id: Optional[str] = None
    level: str
    title: str
    message: Optional[str] = None
    created_ts_ms: int
    read: bool


class AutoRuleOut(ORMModel):
    id: int
    device_id: str
    description: str
    condition: dict[str, Any] = Field(default_factory=dict)
    enabled: bool
    created_ts_ms: int


class AutoRuleCreate(BaseModel):
    device_id: str
    description: str
    condition: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = False


class AutoRuleUpdate(BaseModel):
    description: Optional[str] = None
    condition: Optional[dict[str, Any]] = None
    enabled: Optional[bool] = None


class DeviceLimitUpdate(BaseModel):
    daily_operation_limit: Optional[int] = Field(default=None, ge=0)
    single_feed_limit: Optional[float] = Field(default=None, ge=0)


class DeviceLimitOut(BaseModel):
    device_id: str
    daily_operation_limit: Optional[int] = None
    single_feed_limit: Optional[float] = None
    used_today: int = 0
    updated_ts_ms: int


class SettingsOut(BaseModel):
    temp_min_c: float
    temp_max_c: float
    humidity_min: float
    humidity_max: float
    food_low_g: float
    water_low_g: float
    offline_threshold_s: int
    command_ack_timeout_s: int
    recording_retention_days: int
    smoke_mv_threshold: float
    pir_night_enabled: bool
    pir_night_start: str
    pir_night_end: str


class SettingsUpdate(BaseModel):
    temp_min_c: Optional[float] = None
    temp_max_c: Optional[float] = None
    humidity_min: Optional[float] = None
    humidity_max: Optional[float] = None
    food_low_g: Optional[float] = None
    water_low_g: Optional[float] = None
    offline_threshold_s: Optional[int] = Field(default=None, ge=1)
    command_ack_timeout_s: Optional[int] = Field(default=None, ge=1)
    recording_retention_days: Optional[int] = Field(default=None, ge=1)
    smoke_mv_threshold: Optional[float] = Field(default=None, gt=0)
    pir_night_enabled: Optional[bool] = None
    pir_night_start: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    pir_night_end: Optional[str] = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


class ROIUpdate(BaseModel):
    camera_id: str
    zones: dict[str, Any] = Field(default_factory=dict)


class ROIOut(BaseModel):
    camera_id: str
    zones: dict[str, Any] = Field(default_factory=dict)
    updated_ts_ms: int
