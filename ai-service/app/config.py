"""YAML 配置加载、校验与类型化访问。

每路摄像头一份 YAML（见 configs/cam_bowls.yaml）。本模块只做解析与校验，
不做任何 I/O 之外的副作用；字段含义以配置文件行内注释与 configs/README.md 为准。
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ALLOWED_ZONES = {"food", "water", "forbidden"}
ALLOWED_ANCHORS = {"bottom_center", "center"}
ALLOWED_EVENT_TYPES = {"suspected_eating", "suspected_drinking"}
ALLOWED_DEVICES = {"cuda", "cpu"}
ALLOWED_IDENTITY_MODELS = {"resnet50"}
ALLOWED_TOP_KEYS = {
    "version",
    "camera_id",
    "camera_name",
    "source",
    "source_type",
    "realtime",
    "rtsp_transport",
    "model",
    "inference",
    "zones",
    "zone_rules",
    "feeding",
    "identity",
    "anomalies",
    "mqtt",
    "output",
}


class ConfigError(ValueError):
    """配置缺字段、类型不对或取值越界。"""


# ---------------------------------------------------------------------------
# 配置段
# ---------------------------------------------------------------------------
@dataclass
class ModelConfig:
    weights: str = "weights/yolo11n.pt"
    device: str = "cuda"
    imgsz: int = 640
    conf: float = 0.30
    iou: float = 0.50
    max_det: int = 20
    classes: list[int] = field(default_factory=lambda: [15])
    min_box_px: int = 24


@dataclass
class InferenceConfig:
    infer_fps: float = 3.0
    tracker: str = "bytetrack.yaml"


@dataclass
class ZoneRulesConfig:
    anchor: str = "bottom_center"
    enter_confirm_s: float = 0.6
    leave_grace_s: float = 1.2
    track_lost_s: float = 3.0
    emit_leave_on_lost: bool = True


@dataclass
class FeedingConfig:
    enabled: bool = True
    zones: dict[str, str] = field(default_factory=lambda: {"food": "suspected_eating", "water": "suspected_drinking"})
    min_dwell_s: float = 5.0
    confidence_weight: float = 0.5


@dataclass
class IdentityConfig:
    enabled: bool = False
    gallery_dir: str = "assets/refs"
    model: str = "resnet50"
    embedding_dim: int = 2048
    top1_threshold: float = 0.75
    margin: float = 0.08
    min_frames: int = 5
    ema_alpha: float = 0.3
    min_box_px: int = 48
    blur_laplacian_min: float = 40.0
    shared_zone_policy: str = "uncertain"


@dataclass
class ZoneIntrusionConfig:
    enabled: bool = True
    zones: list[str] = field(default_factory=lambda: ["forbidden"])
    min_dwell_s: float = 1.0


@dataclass
class ProlongedStayConfig:
    enabled: bool = True
    radius_norm: float = 0.05
    duration_s: float = 600.0


@dataclass
class CatConflictConfig:
    enabled: bool = True
    min_cats: int = 2
    max_centroid_dist_norm: float = 0.18
    min_speed_norm: float = 0.15
    duration_s: float = 2.0


@dataclass
class AbnormalActivityConfig:
    enabled: bool = True
    speed_norm: float = 0.35
    duration_s: float = 1.5


@dataclass
class AnomaliesConfig:
    cooldown_s: float = 60.0
    zone_intrusion: ZoneIntrusionConfig = field(default_factory=ZoneIntrusionConfig)
    prolonged_stay: ProlongedStayConfig = field(default_factory=ProlongedStayConfig)
    cat_conflict: CatConflictConfig = field(default_factory=CatConflictConfig)
    abnormal_activity: AbnormalActivityConfig = field(default_factory=AbnormalActivityConfig)


@dataclass
class MqttConfig:
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 1883
    username: str | None = None
    password: str | None = None
    client_id: str = ""
    qos: int = 1
    keepalive: int = 30
    retain: bool = False
    topics: dict[str, str] = field(
        default_factory=lambda: {
            "zone": "pet/ai/{camera_id}/zone",
            "event": "pet/ai/{camera_id}/event",
        }
    )


@dataclass
class OutputConfig:
    jsonl_path: str | None = None
    annotated_video: str | None = None
    snapshot_dir: str | None = None
    log_level: str = "INFO"


@dataclass
class CameraConfig:
    version: int = 1
    camera_id: str = ""
    camera_name: str = ""
    source: str = ""
    source_type: str = "file"
    realtime: bool = True
    rtsp_transport: str = "tcp"

    model: ModelConfig = field(default_factory=ModelConfig)
    inference: InferenceConfig = field(default_factory=InferenceConfig)
    zones: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    zone_rules: ZoneRulesConfig = field(default_factory=ZoneRulesConfig)
    feeding: FeedingConfig = field(default_factory=FeedingConfig)
    identity: IdentityConfig = field(default_factory=IdentityConfig)
    anomalies: AnomaliesConfig = field(default_factory=AnomaliesConfig)
    mqtt: MqttConfig = field(default_factory=MqttConfig)
    output: OutputConfig = field(default_factory=OutputConfig)

    # 非 YAML 字段：配置来源目录（ai-service/），用于解析相对路径
    config_path: Path | None = None
    base_dir: Path | None = None

    # ---- 路径与派生属性 ----
    def resolve_path(self, value: str) -> Path:
        path = Path(value)
        if path.is_absolute():
            return path
        base = self.base_dir or Path.cwd()
        return (base / path).resolve()

    @property
    def device_arg(self) -> int | str:
        """Ultralytics device 参数：cuda -> 0, cuda:N -> N, cpu -> 'cpu'。"""
        dev = self.model.device
        if dev == "cpu":
            return "cpu"
        if dev == "cuda":
            return 0
        if dev.startswith("cuda:"):
            return int(dev.split(":", 1)[1])
        return dev

    def zone_topic(self) -> str:
        return self.mqtt.topics["zone"].format(camera_id=self.camera_id)

    def event_topic(self) -> str:
        return self.mqtt.topics["event"].format(camera_id=self.camera_id)


# ---------------------------------------------------------------------------
# 解析与校验
# ---------------------------------------------------------------------------
def _build_section(cls: type, data: Any, where: str) -> Any:
    if data is None:
        return cls()
    if not isinstance(data, dict):
        raise ConfigError(f"{where} 应为映射（key: value），实际为 {type(data).__name__}")
    allowed = {f.name for f in dataclasses.fields(cls)}
    unknown = set(data) - allowed
    if unknown:
        raise ConfigError(f"{where} 含未知字段: {sorted(unknown)}")
    try:
        return cls(**data)
    except TypeError as exc:  # 例如缺少必填参数
        raise ConfigError(f"{where} 构造失败: {exc}") from exc


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ConfigError(message)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _validate_polygon(zone: str, polygon: Any) -> list[tuple[float, float]]:
    where = f"zones.{zone}"
    _require(isinstance(polygon, list) and len(polygon) >= 3, f"{where} 至少需要 3 个顶点")
    points: list[tuple[float, float]] = []
    for i, point in enumerate(polygon):
        _require(
            isinstance(point, (list, tuple)) and len(point) == 2 and all(_is_number(v) for v in point),
            f"{where}[{i}] 应为 [x, y] 数字坐标",
        )
        x, y = float(point[0]), float(point[1])
        _require(0.0 <= x <= 1.0 and 0.0 <= y <= 1.0, f"{where}[{i}] 坐标须在 0~1 归一化范围内")
        points.append((x, y))
    _require(abs(_polygon_area(points)) > 1e-6, f"{where} 多边形面积过小，请检查顶点顺序")
    return points


def _polygon_area(points: list[tuple[float, float]]) -> float:
    area = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return area / 2.0


def parse_config(raw: Any, config_path: Path | None = None) -> CameraConfig:
    """把 YAML 字典解析为 CameraConfig 并做完整校验（不读文件）。"""
    if not isinstance(raw, dict):
        raise ConfigError("配置文件根节点应为映射")

    unknown_top = set(raw) - ALLOWED_TOP_KEYS
    if unknown_top:
        raise ConfigError(f"配置含未知顶层字段: {sorted(unknown_top)}")

    cfg = CameraConfig()
    cfg.config_path = config_path.resolve() if config_path else None
    if config_path is not None:
        cfg.base_dir = cfg.config_path.parent.parent
    cfg.version = raw.get("version", 1)
    cfg.camera_id = raw.get("camera_id", "")
    cfg.camera_name = raw.get("camera_name", "")
    cfg.source = raw.get("source", "")
    cfg.source_type = raw.get("source_type", "file")
    cfg.realtime = raw.get("realtime", True)
    cfg.rtsp_transport = raw.get("rtsp_transport", "tcp")

    cfg.model = _build_section(ModelConfig, raw.get("model"), "model")
    cfg.inference = _build_section(InferenceConfig, raw.get("inference"), "inference")
    cfg.zone_rules = _build_section(ZoneRulesConfig, raw.get("zone_rules"), "zone_rules")
    cfg.feeding = _build_section(FeedingConfig, raw.get("feeding"), "feeding")
    cfg.identity = _build_section(IdentityConfig, raw.get("identity"), "identity")

    # zones：多边形归一化坐标
    raw_zones = raw.get("zones", {})
    _require(isinstance(raw_zones, dict), "zones 应为映射（zone 名 -> 多边形顶点列表）")
    zones: dict[str, list[tuple[float, float]]] = {}
    for zone, polygon in raw_zones.items():
        _require(zone in ALLOWED_ZONES, f"zones 含不支持的区域名 {zone!r}，可选: {sorted(ALLOWED_ZONES)}")
        zones[zone] = _validate_polygon(zone, polygon)
    cfg.zones = zones

    # anomalies 嵌套段
    raw_anomalies = raw.get("anomalies") or {}
    _require(isinstance(raw_anomalies, dict), "anomalies 应为映射")
    allowed_anomaly_keys = {
        "cooldown_s",
        "zone_intrusion",
        "prolonged_stay",
        "cat_conflict",
        "abnormal_activity",
    }
    unknown_anom = set(raw_anomalies) - allowed_anomaly_keys
    if unknown_anom:
        raise ConfigError(f"anomalies 含未知字段: {sorted(unknown_anom)}")
    cfg.anomalies = AnomaliesConfig(
        cooldown_s=raw_anomalies.get("cooldown_s", AnomaliesConfig.cooldown_s),
        zone_intrusion=_build_section(
            ZoneIntrusionConfig, raw_anomalies.get("zone_intrusion"), "anomalies.zone_intrusion"
        ),
        prolonged_stay=_build_section(
            ProlongedStayConfig, raw_anomalies.get("prolonged_stay"), "anomalies.prolonged_stay"
        ),
        cat_conflict=_build_section(CatConflictConfig, raw_anomalies.get("cat_conflict"), "anomalies.cat_conflict"),
        abnormal_activity=_build_section(
            AbnormalActivityConfig, raw_anomalies.get("abnormal_activity"), "anomalies.abnormal_activity"
        ),
    )

    cfg.mqtt = _build_section(MqttConfig, raw.get("mqtt"), "mqtt")
    cfg.output = _build_section(OutputConfig, raw.get("output"), "output")
    if not cfg.mqtt.client_id:
        cfg.mqtt.client_id = f"purrwatch-ai-{cfg.camera_id}"

    validate_config(cfg)
    return cfg


def validate_config(cfg: CameraConfig) -> None:
    """字段级校验；任何一项不通过抛 ConfigError。"""
    _require(bool(cfg.camera_id) and isinstance(cfg.camera_id, str), "camera_id 不能为空")
    _require(isinstance(cfg.camera_id, str) and "/" not in cfg.camera_id, "camera_id 不能包含 '/'")
    _require(bool(cfg.source), "source 不能为空")
    _require(cfg.source_type in {"file", "rtsp"}, "source_type 只能是 file 或 rtsp")
    _require(isinstance(cfg.realtime, bool), "realtime 应为 true/false")
    _require(cfg.rtsp_transport in {"tcp", "udp"}, "rtsp_transport 只能是 tcp 或 udp")

    # model
    m = cfg.model
    _require(bool(m.weights), "model.weights 不能为空")
    _require(m.device in ALLOWED_DEVICES or m.device.startswith("cuda:"), "model.device 只能是 cuda / cuda:N / cpu")
    _require(isinstance(m.imgsz, int) and m.imgsz >= 32, "model.imgsz 应为 >=32 的整数")
    _require(_is_number(m.conf) and 0 < float(m.conf) <= 1, "model.conf 须在 (0, 1] 内")
    _require(_is_number(m.iou) and 0 < float(m.iou) <= 1, "model.iou 须在 (0, 1] 内")
    _require(isinstance(m.max_det, int) and m.max_det >= 1, "model.max_det 应为 >=1 的整数")
    _require(
        isinstance(m.classes, list) and len(m.classes) >= 1 and all(isinstance(c, int) for c in m.classes),
        "model.classes 应为类别 id 列表，例如 [15]",
    )
    _require(isinstance(m.min_box_px, (int, float)) and m.min_box_px >= 0, "model.min_box_px 不能为负")

    # inference
    inf = cfg.inference
    _require(_is_number(inf.infer_fps) and 0 < float(inf.infer_fps) <= 15, "inference.infer_fps 须在 (0, 15] 内")
    _require(bool(inf.tracker), "inference.tracker 不能为空")

    # zone_rules
    zr = cfg.zone_rules
    _require(zr.anchor in ALLOWED_ANCHORS, f"zone_rules.anchor 只能是 {sorted(ALLOWED_ANCHORS)}")
    _require(_is_number(zr.enter_confirm_s) and zr.enter_confirm_s >= 0, "zone_rules.enter_confirm_s 不能为负")
    _require(_is_number(zr.leave_grace_s) and zr.leave_grace_s >= 0, "zone_rules.leave_grace_s 不能为负")
    _require(_is_number(zr.track_lost_s) and zr.track_lost_s >= 0, "zone_rules.track_lost_s 不能为负")
    _require(isinstance(zr.emit_leave_on_lost, bool), "zone_rules.emit_leave_on_lost 应为 true/false")

    # feeding
    fd = cfg.feeding
    _require(isinstance(fd.enabled, bool), "feeding.enabled 应为 true/false")
    _require(isinstance(fd.zones, dict), "feeding.zones 应为 zone -> event_type 映射")
    for zone, event_type in fd.zones.items():
        _require(zone in cfg.zones, f"feeding.zones 引用了未定义的区域 {zone!r}")
        _require(
            event_type in ALLOWED_EVENT_TYPES,
            f"feeding.zones.{zone} 只能是 {sorted(ALLOWED_EVENT_TYPES)}",
        )
    _require(_is_number(fd.min_dwell_s) and fd.min_dwell_s >= 0, "feeding.min_dwell_s 不能为负")
    _require(
        _is_number(fd.confidence_weight) and 0 <= fd.confidence_weight <= 1, "feeding.confidence_weight 须在 [0, 1]"
    )

    # identity
    ident = cfg.identity
    _require(isinstance(ident.enabled, bool), "identity.enabled 应为 true/false")
    _require(ident.model in ALLOWED_IDENTITY_MODELS, f"identity.model 暂只支持 {sorted(ALLOWED_IDENTITY_MODELS)}")
    _require(_is_number(ident.top1_threshold) and 0 <= ident.top1_threshold <= 1, "identity.top1_threshold 须在 [0, 1]")
    _require(_is_number(ident.margin) and 0 <= ident.margin <= 1, "identity.margin 须在 [0, 1]")
    _require(isinstance(ident.min_frames, int) and ident.min_frames >= 1, "identity.min_frames 应为 >=1 的整数")
    _require(_is_number(ident.ema_alpha) and 0 < ident.ema_alpha <= 1, "identity.ema_alpha 须在 (0, 1]")
    _require(ident.shared_zone_policy == "uncertain", "identity.shared_zone_policy 目前只支持 uncertain")

    # anomalies
    an = cfg.anomalies
    _require(_is_number(an.cooldown_s) and an.cooldown_s >= 0, "anomalies.cooldown_s 不能为负")
    zi = an.zone_intrusion
    _require(isinstance(zi.enabled, bool), "anomalies.zone_intrusion.enabled 应为 true/false")
    _require(isinstance(zi.zones, list), "anomalies.zone_intrusion.zones 应为列表")
    for zone in zi.zones:
        _require(zone in cfg.zones, f"anomalies.zone_intrusion 引用了未定义的区域 {zone!r}")
    _require(_is_number(zi.min_dwell_s) and zi.min_dwell_s >= 0, "anomalies.zone_intrusion.min_dwell_s 不能为负")

    ps = an.prolonged_stay
    _require(isinstance(ps.enabled, bool), "anomalies.prolonged_stay.enabled 应为 true/false")
    _require(_is_number(ps.radius_norm) and 0 < ps.radius_norm <= 1, "anomalies.prolonged_stay.radius_norm 须在 (0, 1]")
    _require(_is_number(ps.duration_s) and ps.duration_s > 0, "anomalies.prolonged_stay.duration_s 须 > 0")

    cc = an.cat_conflict
    _require(isinstance(cc.enabled, bool), "anomalies.cat_conflict.enabled 应为 true/false")
    _require(isinstance(cc.min_cats, int) and cc.min_cats >= 2, "anomalies.cat_conflict.min_cats 应为 >=2 的整数")
    _require(
        _is_number(cc.max_centroid_dist_norm) and 0 < cc.max_centroid_dist_norm <= 2,
        "anomalies.cat_conflict.max_centroid_dist_norm 须在 (0, 2]",
    )
    _require(_is_number(cc.min_speed_norm) and cc.min_speed_norm >= 0, "anomalies.cat_conflict.min_speed_norm 不能为负")
    _require(_is_number(cc.duration_s) and cc.duration_s > 0, "anomalies.cat_conflict.duration_s 须 > 0")

    aa = an.abnormal_activity
    _require(isinstance(aa.enabled, bool), "anomalies.abnormal_activity.enabled 应为 true/false")
    _require(_is_number(aa.speed_norm) and aa.speed_norm > 0, "anomalies.abnormal_activity.speed_norm 须 > 0")
    _require(_is_number(aa.duration_s) and aa.duration_s > 0, "anomalies.abnormal_activity.duration_s 须 > 0")

    # mqtt
    mq = cfg.mqtt
    _require(isinstance(mq.enabled, bool), "mqtt.enabled 应为 true/false")
    _require(bool(mq.host), "mqtt.host 不能为空")
    _require(isinstance(mq.port, int) and 1 <= mq.port <= 65535, "mqtt.port 须在 1~65535")
    _require(mq.qos in {0, 1, 2}, "mqtt.qos 只能是 0 / 1 / 2")
    _require(isinstance(mq.keepalive, int) and mq.keepalive > 0, "mqtt.keepalive 须为正整数")
    _require(isinstance(mq.retain, bool), "mqtt.retain 应为 true/false")
    _require(isinstance(mq.topics, dict) and {"zone", "event"} <= set(mq.topics), "mqtt.topics 需包含 zone 和 event")
    for key in ("zone", "event"):
        _require("{camera_id}" in str(mq.topics[key]), f"mqtt.topics.{key} 必须包含 {{camera_id}} 占位符")

    # output
    out = cfg.output
    _require(
        isinstance(out.log_level, str) and out.log_level.upper() in {"DEBUG", "INFO", "WARNING", "ERROR"},
        "output.log_level 只能是 DEBUG/INFO/WARNING/ERROR",
    )


def load_config(path: str | Path) -> CameraConfig:
    """读取 YAML 文件并返回已校验的 CameraConfig。"""
    config_path = Path(path)
    if not config_path.is_file():
        raise ConfigError(f"配置文件不存在: {config_path}")
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML 解析失败: {config_path}: {exc}") from exc
    return parse_config(raw, config_path=config_path)


def config_to_dict(cfg: CameraConfig) -> dict[str, Any]:
    """转回纯字典（不包含路径元数据），便于日志与测试。"""
    data = dataclasses.asdict(cfg)
    data.pop("config_path", None)
    data.pop("base_dir", None)
    data["zones"] = {zone: [list(p) for p in poly] for zone, poly in cfg.zones.items()}
    return data
