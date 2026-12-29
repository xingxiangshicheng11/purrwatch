"""AI 视觉主流水线：视频源 → 检测跟踪 → 区域状态机 → 异常规则 → MQTT/JSONL。"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import CameraConfig
from .detector import Detector
from .edge_adapter import EdgeAdapter
from .identity import DEFAULT_UNKNOWN
from .publisher import Publisher
from .sources import VideoSource
from .visualize import Visualizer
from .zones import Observation

logger = logging.getLogger("app.pipeline")


@dataclass
class RunStats:
    frames: int = 0
    detections: int = 0
    zone_events: int = 0
    events: int = 0
    elapsed_s: float = 0.0
    event_types: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "frames": self.frames,
            "detections": self.detections,
            "zone_events": self.zone_events,
            "events": self.events,
            "elapsed_s": round(self.elapsed_s, 2),
            "event_types": dict(self.event_types),
        }


def _resolve_source(cfg: CameraConfig, source_override: str | None) -> str:
    raw = source_override if source_override else cfg.source
    if raw.startswith(("rtsp://", "http://", "https://", "rtmp://")):
        return raw
    return str(cfg.resolve_path(raw))


def _resolve_weights(cfg: CameraConfig) -> str:
    weights = cfg.model.weights
    path = Path(weights)
    if path.is_absolute():
        return str(path)
    candidate = cfg.resolve_path(weights)
    if candidate.exists():
        return str(candidate)
    # 形如 "yolo11n.pt" 的裸文件名交给 Ultralytics 自动下载；带目录的路径原样传递便于报错定位
    if "/" in weights or "\\" in weights:
        return str(candidate)
    return weights


def _resolve_output(cfg: CameraConfig, value: str | None) -> Path | None:
    if not value:
        return None
    return cfg.resolve_path(value)


def _make_snapshot_writer(cfg: CameraConfig):
    raw_dir = cfg.output.snapshot_dir
    env_storage = os.getenv("PURRWATCH_STORAGE_DIR", "").strip()
    if env_storage:
        snapshot_dir = Path(env_storage).resolve() / "snapshots" / cfg.camera_id
    elif raw_dir:
        snapshot_dir = cfg.resolve_path(str(raw_dir))
    else:
        return None

    def write(frame: Any, event_id: str) -> bool:
        if frame is None or not event_id:
            return False
        try:
            import cv2

            snapshot_dir.mkdir(parents=True, exist_ok=True)
            return bool(cv2.imwrite(str(snapshot_dir / f"{event_id}.jpg"), frame))
        except Exception:  # noqa: BLE001
            logger.warning("事件抓拍保存失败: %s", event_id, exc_info=True)
            return False

    return write


def run(
    cfg: CameraConfig,
    *,
    dry_run: bool = False,
    jsonl_path: str | Path | None = None,
    annotated_video: str | Path | None = None,
    source_override: str | None = None,
    realtime: bool | None = None,
    max_frames: int | None = None,
    frame_source=None,
    detector_backend=None,
    display=None,
) -> RunStats:
    """运行一次分析。异常由调用方（main）处理；本函数保证释放视频/发布器/视频写入器。"""
    started = time.monotonic()
    stats = RunStats()

    source_value = _resolve_source(cfg, source_override)
    source_type = cfg.source_type
    if source_override and "://" in source_override:
        source_type = "rtsp"
    effective_realtime = cfg.realtime if realtime is None else bool(realtime)

    source = (
        frame_source
        if frame_source is not None
        else VideoSource(
            source_value,
            source_type,
            infer_fps=cfg.inference.infer_fps,
            realtime=effective_realtime,
            rtsp_transport=cfg.rtsp_transport,
            reconnect=True,
        )
    )
    detector = (
        detector_backend
        if detector_backend is not None
        else Detector(
            weights=_resolve_weights(cfg),
            device=cfg.device_arg,
            imgsz=cfg.model.imgsz,
            conf=cfg.model.conf,
            iou=cfg.model.iou,
            max_det=cfg.model.max_det,
            classes=cfg.model.classes,
            min_box_px=cfg.model.min_box_px,
            tracker=cfg.inference.tracker,
        )
    )
    jsonl_target = Path(jsonl_path) if jsonl_path else _resolve_output(cfg, cfg.output.jsonl_path)
    annotated_target = Path(annotated_video) if annotated_video else _resolve_output(cfg, cfg.output.annotated_video)
    publisher = Publisher(cfg, dry_run=dry_run, jsonl_path=jsonl_target)
    visualizer: Visualizer | None = None

    snapshot_writer = None if dry_run or jsonl_target is not None else _make_snapshot_writer(cfg)
    adapter = EdgeAdapter(cfg, publisher, snapshot_writer=snapshot_writer)
    frames = source.frames()
    try:
        for packet in frames:
            ts_ms = packet.ts_ms
            frame = packet.frame
            height, width = frame.shape[:2]

            detections = detector.track(frame)
            observations = [
                Observation(track_id=int(d.track_id), bbox=d.bbox, confidence=d.confidence)
                for d in detections
                if d.track_id is not None
            ]
            observations = adapter.process(ts_ms, observations, width, height, frame=frame)
            stats.detections += len(observations)
            stats.zone_events = adapter.zone_count
            stats.event_types = dict(adapter.event_types)
            stats.events = sum(stats.event_types.values())

            if display is not None:
                display(frame, observations, adapter.zones)

            if annotated_target is not None:
                if visualizer is None:
                    visualizer = Visualizer(annotated_target, cfg.inference.infer_fps, (width, height))
                identities_now = {o.track_id: DEFAULT_UNKNOWN for o in observations}
                canvas = visualizer.draw(
                    frame,
                    ts_ms=ts_ms,
                    observations=observations,
                    identities=identities_now,
                    zones=adapter.zones,
                )
                visualizer.write(canvas)

            stats.frames += 1
            if stats.frames % 100 == 0:
                logger.info(
                    "进度: 已处理 %d 帧，区域事件 %d，业务事件 %d", stats.frames, stats.zone_events, stats.events
                )
            if max_frames is not None and stats.frames >= max_frames:
                logger.info("达到 max_frames=%d，提前结束", max_frames)
                break

    finally:
        try:
            adapter.finish()
            stats.zone_events = adapter.zone_count
            stats.event_types = dict(adapter.event_types)
            stats.events = sum(stats.event_types.values())
        finally:
            try:
                if hasattr(frames, "close"):
                    frames.close()
            finally:
                try:
                    if visualizer is not None:
                        visualizer.close()
                finally:
                    publisher.close()
                    stats.elapsed_s = time.monotonic() - started
                    logger.info("运行结束: %s", stats.as_dict())

    return stats
