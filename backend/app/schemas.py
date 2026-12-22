from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HealthOut(BaseModel):
    status: str
    service: str
    version: str


class CameraOut(ORMModel):
    id: str
    name: str
    location: Optional[str] = None
    rtsp_url: Optional[str] = None
    hls_url: Optional[str] = None
    status: str
    created_ts_ms: int


class CatCreate(BaseModel):
    name: str
    breed: Optional[str] = None
    age: Optional[int] = None
    weight_kg: Optional[float] = None
    reference_images: list[str] = Field(default_factory=list)


class CatOut(ORMModel):
    id: int
    name: str
    breed: Optional[str] = None
    age: Optional[int] = None
    weight_kg: Optional[float] = None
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
    sampling_mode: str


class RecordingOut(ORMModel):
    id: int
    camera_id: str
    file_path: str
    start_ts_ms: int
    end_ts_ms: int
    size_mb: Optional[float] = None
    status: str


class DeviceOut(BaseModel):
    id: str
    name: str
    device_type: str
    online: bool
    state: dict[str, Any] = Field(default_factory=dict)
    authorized: bool = False
    created_ts_ms: int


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
