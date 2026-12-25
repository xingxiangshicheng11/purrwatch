"""独立视频检测跟踪 CLI（YOLO26n + Ultralytics ByteTrack）。

流程：读取配置 → 初始化模型 → 初始化视频 → 逐帧跟踪 →（可选 ROI 状态/事件）→
可视化 → 显示/保存 → 释放资源。
支持可选 ROI（复用 zones.ZoneTracker）；不涉及 MQTT、复杂异常事件、个体识别，
也不修改现有 `app/main.py` 主服务。
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import logging
import math
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import yaml

from .config import ALLOWED_ANCHORS, ZoneRulesConfig
from .events import build_zone_payload
from .tracker import ByteTrackTracker, TrackedObject
from .video_reader import VideoOpenError, VideoReader
from .visualizer import TrackingVisualizer
from .zones import Observation, ZoneEvent, ZoneTracker, polygon_area

logger = logging.getLogger("app.tracking_main")

AI_SERVICE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_CONFIG_PATH = AI_SERVICE_DIR / "configs" / "tracking.yaml"
TRACKING_CAMERA_ID = "tracking"

REQUIRED_KEYS = (
    "model_path",
    "device",
    "classes",
    "conf",
    "iou",
    "imgsz",
    "source_video",
    "output_video",
    "tracker",
    "show",
    "save",
    "line_width",
    "show_fps",
    "show_frame_index",
)
OPTIONAL_KEYS = ("roi",)
ALLOWED_ROI_ZONES = ("food", "water", "forbidden")
ALLOWED_ROI_KEYS = {"enabled", "show_zones", "zones", "labels", "colors", "zone_rules"}


class TrackingConfigError(ValueError):
    """tracking.yaml 字段缺失、类型错误或取值越界。"""


@dataclass(frozen=True)
class TrackingRoiConfig:
    """独立跟踪入口的可选 ROI 配置；未配置时默认关闭。"""

    enabled: bool = False
    zones: dict[str, tuple[tuple[float, float], ...]] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    colors: dict[str, tuple[int, int, int]] = field(default_factory=dict)
    show_zones: bool = True
    zone_rules: ZoneRulesConfig = field(default_factory=ZoneRulesConfig)


@dataclass(frozen=True)
class TrackingConfig:
    model_path: Path
    device: int | str
    classes: tuple[int, ...]
    conf: float
    iou: float
    imgsz: int
    source_video: Path
    output_video: Path | None
    tracker: str
    show: bool
    save: bool
    line_width: int
    show_fps: bool
    show_frame_index: bool
    roi: TrackingRoiConfig = field(default_factory=TrackingRoiConfig)


@dataclass
class TrackingSummary:
    source_video: str
    output_video: str | None
    device: int | str
    tracker: str
    frames_processed: int = 0
    frames_written: int = 0
    total_detections: int = 0
    untracked_detections: int = 0
    unique_track_ids: list[int] = dataclasses.field(default_factory=list)
    track_id_frame_counts: dict[int, int] = dataclasses.field(default_factory=dict)
    average_fps: float = 0.0
    elapsed_s: float = 0.0
    stopped_by_user: bool = False
    zone_events: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "source_video": self.source_video,
            "output_video": self.output_video,
            "device": self.device,
            "tracker": self.tracker,
            "frames_processed": self.frames_processed,
            "frames_written": self.frames_written,
            "total_detections": self.total_detections,
            "untracked_detections": self.untracked_detections,
            "unique_track_ids": self.unique_track_ids,
            "track_id_frame_counts": {str(k): v for k, v in self.track_id_frame_counts.items()},
            "average_fps": round(self.average_fps, 2),
            "elapsed_s": round(self.elapsed_s, 3),
            "stopped_by_user": self.stopped_by_user,
        }
        # ROI 关闭且无事件时不增加字段，保持原有跟踪摘要输出完全兼容。
        if self.zone_events:
            data["zone_events"] = self.zone_events
        return data


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise TrackingConfigError(message)


def _resolve_path(value: str, base_dir: Path) -> Path:
    path = Path(value).expanduser()
    if path.is_absolute():
        return path
    return (base_dir / path).resolve()


def validate_device(value: Any) -> int | str:
    """校验 device：cpu / cuda / cuda:N 或非负 GPU 序号。"""
    if isinstance(value, bool):
        raise TrackingConfigError("device 只能是 cpu / cuda / cuda:N / 非负整数")
    if isinstance(value, int):
        if value < 0:
            raise TrackingConfigError("device GPU 序号不能为负")
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"cpu", "cuda"}:
            return lowered
        if lowered.startswith("cuda:") and lowered[5:].isdigit():
            return lowered
    raise TrackingConfigError(f"device 只能是 cpu / cuda / cuda:N / 非负整数，实际为 {value!r}")


def _parse_roi_polygon(zone: str, polygon: Any) -> tuple[tuple[float, float], ...]:
    where = f"roi.zones.{zone}"
    _require(isinstance(polygon, (list, tuple)), f"{where} 应为顶点列表")
    _require(len(polygon) >= 3, f"{where} 至少需要 3 个顶点")
    points: list[tuple[float, float]] = []
    for index, point in enumerate(polygon):
        _require(
            isinstance(point, (list, tuple)) and len(point) == 2,
            f"{where}[{index}] 应为 [x, y] 坐标",
        )
        x, y = point
        _require(
            _is_number(x) and _is_number(y) and math.isfinite(float(x)) and math.isfinite(float(y)),
            f"{where}[{index}] 坐标须为数字",
        )
        xf, yf = float(x), float(y)
        _require(0.0 <= xf <= 1.0 and 0.0 <= yf <= 1.0, f"{where}[{index}] 坐标须在 0~1 归一化范围内")
        points.append((xf, yf))
    _require(polygon_area(points) > 1e-6, f"{where} 多边形面积过小，请检查顶点顺序")
    return tuple(points)


def _parse_roi_zone_rules(raw: Any) -> ZoneRulesConfig:
    if raw is None:
        return ZoneRulesConfig()
    _require(isinstance(raw, dict), "roi.zone_rules 应为映射（key: value）")
    allowed = {f.name for f in dataclasses.fields(ZoneRulesConfig)}
    unknown = sorted(set(raw) - allowed)
    _require(not unknown, f"roi.zone_rules 含未知字段: {unknown}")
    defaults = ZoneRulesConfig()
    anchor = raw.get("anchor", defaults.anchor)
    _require(
        isinstance(anchor, str) and anchor in ALLOWED_ANCHORS,
        f"roi.zone_rules.anchor 只能是 {sorted(ALLOWED_ANCHORS)}",
    )
    durations: dict[str, float] = {}
    for key in ("enter_confirm_s", "leave_grace_s", "track_lost_s"):
        value = raw.get(key, getattr(defaults, key))
        _require(
            _is_number(value) and math.isfinite(float(value)) and float(value) >= 0,
            f"roi.zone_rules.{key} 应为 >=0 的数字",
        )
        durations[key] = float(value)
    emit_leave = raw.get("emit_leave_on_lost", defaults.emit_leave_on_lost)
    _require(isinstance(emit_leave, bool), "roi.zone_rules.emit_leave_on_lost 应为 true/false")
    return ZoneRulesConfig(anchor=anchor, emit_leave_on_lost=emit_leave, **durations)


def parse_roi_config(raw: Any) -> TrackingRoiConfig:
    """解析可选 roi 配置；缺省时返回 enabled=False 的默认配置。"""
    if raw is None:
        return TrackingRoiConfig()
    _require(isinstance(raw, dict), "roi 应为映射（key: value）")
    unknown = sorted(set(raw) - ALLOWED_ROI_KEYS)
    _require(not unknown, f"roi 含未知字段: {unknown}")

    enabled = raw.get("enabled", False)
    show_zones = raw.get("show_zones", True)
    _require(isinstance(enabled, bool), "roi.enabled 应为 true/false")
    _require(isinstance(show_zones, bool), "roi.show_zones 应为 true/false")

    zones_raw = raw.get("zones", {})
    _require(isinstance(zones_raw, dict), "roi.zones 应为映射（区域名 -> 多边形顶点列表）")
    zones: dict[str, tuple[tuple[float, float], ...]] = {}
    for zone, polygon in zones_raw.items():
        _require(
            isinstance(zone, str) and zone in ALLOWED_ROI_ZONES,
            f"roi.zones 含不支持的区域名 {zone!r}，可选: {list(ALLOWED_ROI_ZONES)}",
        )
        zones[zone] = _parse_roi_polygon(zone, polygon)
    if enabled:
        _require(bool(zones), "roi.enabled=true 时 roi.zones 不能为空")

    labels_raw = raw.get("labels", None)
    labels: dict[str, str] = {}
    if labels_raw is not None:
        _require(isinstance(labels_raw, dict), "roi.labels 应为映射（区域名 -> 标签）")
        for zone, label in labels_raw.items():
            _require(zone in zones, f"roi.labels 引用了未定义的区域 {zone!r}")
            _require(isinstance(label, str) and bool(label.strip()), f"roi.labels.{zone} 应为非空字符串")
            labels[zone] = label

    colors_raw = raw.get("colors", None)
    colors: dict[str, tuple[int, int, int]] = {}
    if colors_raw is not None:
        _require(isinstance(colors_raw, dict), "roi.colors 应为映射（区域名 -> BGR 颜色）")
        for zone, color in colors_raw.items():
            _require(zone in zones, f"roi.colors 引用了未定义的区域 {zone!r}")
            _require(
                isinstance(color, (list, tuple))
                and len(color) == 3
                and all(isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255 for c in color),
                f"roi.colors.{zone} 应为 3 个 0~255 整数（BGR）",
            )
            colors[zone] = (int(color[0]), int(color[1]), int(color[2]))

    zone_rules = _parse_roi_zone_rules(raw.get("zone_rules"))
    return TrackingRoiConfig(
        enabled=enabled,
        zones=zones,
        labels=labels,
        colors=colors,
        show_zones=show_zones,
        zone_rules=zone_rules,
    )


def frame_timestamp_ms(frame_index: int, fps: float) -> int:
    """根据 1 起始帧序号和视频 FPS 计算视频内毫秒时间戳（首帧为 0ms）。"""
    _require(
        isinstance(frame_index, int) and not isinstance(frame_index, bool) and frame_index >= 1,
        "frame_index 应为 >=1 的整数",
    )
    _require(_is_number(fps) and math.isfinite(float(fps)) and float(fps) > 0, "fps 应为 >0 的有限数字")
    return int(round((frame_index - 1) * 1000.0 / float(fps)))


def tracked_objects_to_observations(objects: Sequence[TrackedObject]) -> list[Observation]:
    """将跟踪结果转换为 ZoneTracker 使用的 Observation，忽略 track_id 为 None 的检测。"""
    observations: list[Observation] = []
    for obj in objects:
        if obj.track_id is None:
            continue
        x1, y1, x2, y2 = obj.bbox
        observations.append(
            Observation(
                track_id=int(obj.track_id),
                bbox=(float(x1), float(y1), float(x2), float(y2)),
                confidence=float(obj.confidence),
            )
        )
    return observations


def parse_tracking_config(raw: Any, *, base_dir: Path = AI_SERVICE_DIR) -> TrackingConfig:
    """把 YAML 映射解析为 TrackingConfig 并做完整校验。"""
    if not isinstance(raw, dict):
        raise TrackingConfigError("tracking.yaml 根节点应为映射")
    allowed_keys = set(REQUIRED_KEYS) | set(OPTIONAL_KEYS)
    unknown = sorted(set(raw) - allowed_keys)
    if unknown:
        raise TrackingConfigError(f"tracking.yaml 含未知字段: {unknown}")
    missing = sorted(set(REQUIRED_KEYS) - set(raw))
    if missing:
        raise TrackingConfigError(f"tracking.yaml 缺少字段: {missing}")

    model_path_raw = raw["model_path"]
    _require(isinstance(model_path_raw, str) and bool(model_path_raw.strip()), "model_path 必须为非空字符串")
    source_raw = raw["source_video"]
    _require(isinstance(source_raw, str) and bool(source_raw.strip()), "source_video 必须为非空字符串")

    device = validate_device(raw["device"])

    classes_raw = raw["classes"]
    _require(
        isinstance(classes_raw, list)
        and len(classes_raw) >= 1
        and all(isinstance(c, int) and not isinstance(c, bool) and c >= 0 for c in classes_raw),
        "classes 应为非空非负整数列表，例如 [0]",
    )
    classes = tuple(int(c) for c in classes_raw)

    conf = raw["conf"]
    iou = raw["iou"]
    _require(_is_number(conf) and 0 < float(conf) <= 1, "conf 须在 (0, 1] 内")
    _require(_is_number(iou) and 0 < float(iou) <= 1, "iou 须在 (0, 1] 内")

    imgsz = raw["imgsz"]
    _require(isinstance(imgsz, int) and not isinstance(imgsz, bool) and imgsz >= 32, "imgsz 应为 >=32 的整数")

    tracker = raw["tracker"]
    _require(isinstance(tracker, str) and bool(tracker.strip()), "tracker 必须为非空字符串")

    show = raw["show"]
    save = raw["save"]
    show_fps = raw["show_fps"]
    show_frame_index = raw["show_frame_index"]
    for key, value in (
        ("show", show),
        ("save", save),
        ("show_fps", show_fps),
        ("show_frame_index", show_frame_index),
    ):
        _require(isinstance(value, bool), f"{key} 应为 true/false")

    line_width = raw["line_width"]
    _require(
        isinstance(line_width, int) and not isinstance(line_width, bool) and line_width >= 1,
        "line_width 应为 >=1 的整数",
    )

    output_raw = raw["output_video"]
    if save:
        _require(isinstance(output_raw, str) and bool(output_raw.strip()), "save=true 时 output_video 必须为非空路径")
        output_video: Path | None = _resolve_path(output_raw, base_dir)
    else:
        _require(
            output_raw is None or isinstance(output_raw, str),
            "output_video 应为路径字符串或 null",
        )
        output_video = _resolve_path(output_raw, base_dir) if output_raw else None

    return TrackingConfig(
        model_path=_resolve_path(model_path_raw, base_dir),
        device=device,
        classes=classes,
        conf=float(conf),
        iou=float(iou),
        imgsz=int(imgsz),
        source_video=_resolve_path(source_raw, base_dir),
        output_video=output_video,
        tracker=tracker,
        show=show,
        save=save,
        line_width=int(line_width),
        show_fps=show_fps,
        show_frame_index=show_frame_index,
        roi=parse_roi_config(raw.get("roi")),
    )


def load_tracking_config(path: str | Path, *, base_dir: Path = AI_SERVICE_DIR) -> TrackingConfig:
    """读取并校验独立跟踪配置文件。"""
    config_path = Path(path)
    if not config_path.is_file():
        raise TrackingConfigError(f"配置文件不存在: {config_path}")
    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise TrackingConfigError(f"YAML 解析失败: {config_path}: {exc}") from exc
    return parse_tracking_config(raw, base_dir=base_dir)


def apply_overrides(
    cfg: TrackingConfig,
    *,
    source_video: str | None = None,
    output_video: str | None = None,
    device: Any = None,
    show: bool | None = None,
    save: bool | None = None,
) -> TrackingConfig:
    """应用 CLI 覆盖项；相对路径仍以 ai-service/ 为基准。"""
    changes: dict[str, Any] = {}
    if source_video:
        changes["source_video"] = _resolve_path(source_video, AI_SERVICE_DIR)
    if output_video:
        changes["output_video"] = _resolve_path(output_video, AI_SERVICE_DIR)
    if device is not None:
        parsed_device = int(device) if isinstance(device, str) and device.strip().isdigit() else device
        changes["device"] = validate_device(parsed_device)
    if show is not None:
        changes["show"] = bool(show)
    if save is not None:
        changes["save"] = bool(save)
    if not changes:
        return cfg
    updated = dataclasses.replace(cfg, **changes)
    if updated.save and updated.output_video is None:
        raise TrackingConfigError("save=true 时 output_video 不能为空")
    return updated


def run_tracking(cfg: TrackingConfig, *, max_frames: int | None = None) -> TrackingSummary:
    """执行一次独立视频跟踪；异常由调用方处理，本函数保证释放视频与输出资源。"""
    if max_frames is not None and max_frames <= 0:
        raise ValueError(f"max_frames 必须 >= 1: {max_frames}")
    roi = cfg.roi
    if roi.enabled and not roi.zones:
        raise ValueError("roi.enabled=true 时需要至少配置一个 ROI 区域")

    tracker = ByteTrackTracker(
        weights=cfg.model_path,
        device=cfg.device,
        imgsz=cfg.imgsz,
        conf=cfg.conf,
        iou=cfg.iou,
        classes=cfg.classes,
        tracker=cfg.tracker,
    )
    logger.info("初始化跟踪模型: %s (device=%s)", cfg.model_path, cfg.device)
    tracker.load()  # 先加载模型；权重不存在时在打开视频前明确报错

    reader = VideoReader(cfg.source_video)
    visualizer: TrackingVisualizer | None = None
    summary = TrackingSummary(
        source_video=str(cfg.source_video),
        output_video=str(cfg.output_video) if cfg.save and cfg.output_video else None,
        device=cfg.device,
        tracker=cfg.tracker,
    )
    track_counts: dict[int, int] = {}
    active_started = time.perf_counter()
    paused_total = 0.0

    zone_tracker: ZoneTracker | None = None
    if roi.enabled:
        zone_tracker = ZoneTracker(
            roi.zones,
            anchor=roi.zone_rules.anchor,
            enter_confirm_s=roi.zone_rules.enter_confirm_s,
            leave_grace_s=roi.zone_rules.leave_grace_s,
            track_lost_s=roi.zone_rules.track_lost_s,
            emit_leave_on_lost=roi.zone_rules.emit_leave_on_lost,
        )

    def record_zone_event(event: ZoneEvent) -> None:
        payload = build_zone_payload(TRACKING_CAMERA_ID, event, identity=None)
        summary.zone_events.append(payload)
        if event.state == "enter":
            logger.info(
                "ROI ENTER zone=%s track_id=%d ts_ms=%d confidence=%.3f shared=%s",
                event.zone,
                event.track_id,
                event.ts_ms,
                event.confidence,
                event.shared,
            )
        else:
            logger.info(
                "ROI LEAVE zone=%s track_id=%d ts_ms=%d confidence=%.3f dwell_s=%s reason=%s shared=%s",
                event.zone,
                event.track_id,
                event.ts_ms,
                event.confidence,
                event.dwell_s,
                event.reason,
                event.shared,
            )

    try:
        visualizer = TrackingVisualizer(
            fps=reader.fps,
            frame_size=(reader.width, reader.height),
            output_path=cfg.output_video,
            show=cfg.show,
            save=cfg.save,
            line_width=cfg.line_width,
            show_fps=cfg.show_fps,
            show_frame_index=cfg.show_frame_index,
            zones=roi.zones if roi.enabled else None,
            zone_labels=roi.labels if roi.enabled else None,
            zone_colors=roi.colors if roi.enabled else None,
            show_zones=bool(roi.enabled and roi.show_zones),
        )
        logger.info(
            "开始处理视频: %s | %dx%d | %.2f FPS | 元数据帧数=%d | show=%s save=%s roi=%s",
            cfg.source_video,
            reader.width,
            reader.height,
            reader.fps,
            reader.frame_count,
            cfg.show,
            cfg.save,
            roi.enabled,
        )
        last_ts_ms: int | None = None

        for frame in reader.frames():
            if max_frames is not None and summary.frames_processed >= max_frames:
                break
            objects = tracker.track(frame)
            summary.frames_processed += 1
            summary.total_detections += len(objects)
            for obj in objects:
                if obj.track_id is None:
                    summary.untracked_detections += 1
                else:
                    track_counts[obj.track_id] = track_counts.get(obj.track_id, 0) + 1

            if zone_tracker is not None:
                ts_ms = frame_timestamp_ms(summary.frames_processed, reader.fps)
                last_ts_ms = ts_ms
                observations = tracked_objects_to_observations(objects)
                for event in zone_tracker.update(ts_ms, observations, (reader.width, reader.height)):
                    record_zone_event(event)

            active_elapsed = max(1e-6, time.perf_counter() - active_started - paused_total)
            fps = summary.frames_processed / active_elapsed
            annotated = visualizer.draw(frame, objects, frame_index=summary.frames_processed, fps=fps)
            visualizer.write(annotated)

            if cfg.show:
                visualizer.show_frame(annotated)
                key = visualizer.wait_key(1)
                if key in (ord("q"), ord("Q")):
                    summary.stopped_by_user = True
                    logger.info("用户按 Q 退出（已处理 %d 帧）", summary.frames_processed)
                    break
                if key in (ord("p"), ord("P")):
                    paused_started = time.perf_counter()
                    logger.info("已暂停，按 P 继续，按 Q 退出")
                    while True:
                        pause_key = visualizer.wait_key(30)
                        if pause_key in (ord("q"), ord("Q")):
                            summary.stopped_by_user = True
                            logger.info("暂停中按 Q 退出（已处理 %d 帧）", summary.frames_processed)
                            break
                        if pause_key in (ord("p"), ord("P")):
                            logger.info("继续播放")
                            break
                    paused_total += time.perf_counter() - paused_started
                    if summary.stopped_by_user:
                        break

            if summary.frames_processed == 1 or summary.frames_processed % 60 == 0:
                logger.info(
                    "进度: 第 %d 帧 | 当前检测 %d | FPS %.1f",
                    summary.frames_processed,
                    len(objects),
                    fps,
                )

        if zone_tracker is not None and last_ts_ms is not None:
            for event in zone_tracker.flush(last_ts_ms):
                record_zone_event(event)

        active_elapsed = max(1e-6, time.perf_counter() - active_started - paused_total)
        summary.elapsed_s = active_elapsed
        summary.average_fps = summary.frames_processed / active_elapsed if summary.frames_processed else 0.0
        summary.frames_written = visualizer.frames_written
        summary.track_id_frame_counts = dict(sorted(track_counts.items()))
        summary.unique_track_ids = sorted(track_counts)
        return summary
    finally:
        if visualizer is not None:
            visualizer.close()
        reader.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="PurrWatch 独立视频检测跟踪：YOLO26n + Ultralytics ByteTrack（检测/跟踪/可选 ROI/可视化）"
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="tracking.yaml 路径")
    parser.add_argument("--source", default=None, help="覆盖 source_video（相对路径以 ai-service/ 为基准）")
    parser.add_argument("--output", default=None, help="覆盖 output_video（相对路径以 ai-service/ 为基准）")
    parser.add_argument("--device", default=None, help="覆盖 device：0 / cuda / cuda:N / cpu")
    parser.add_argument("--no-show", action="store_true", help="关闭实时窗口（适合无界面/自动运行）")
    parser.add_argument("--no-save", action="store_true", help="不保存输出视频")
    parser.add_argument("--max-frames", type=int, default=None, help="最多处理 N 帧（调试）")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        cfg = load_tracking_config(args.config)
        cfg = apply_overrides(
            cfg,
            source_video=args.source,
            output_video=args.output,
            device=args.device,
            show=False if args.no_show else None,
            save=False if args.no_save else None,
        )
        if args.max_frames is not None and args.max_frames <= 0:
            raise TrackingConfigError("--max-frames 必须 >= 1")
        summary = run_tracking(cfg, max_frames=args.max_frames)
    except (TrackingConfigError, VideoOpenError, FileNotFoundError, ValueError, RuntimeError, OSError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary.as_dict(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
