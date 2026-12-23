"""AI 视觉主流水线：视频源 → 检测跟踪 → 身份 → 区域状态机 → 异常规则 → MQTT/JSONL。"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import CameraConfig
from .detector import Detector
from .events import EventIdGenerator, build_anomaly_payload, build_feeding_payload, build_zone_payload
from .identity import IdentityRecognizer, IdentityResult
from .publisher import Publisher
from .rules import AnomalyEngine
from .sources import FramePacket, VideoSource
from .visualize import Visualizer
from .zones import Observation, ZoneEvent, ZoneTracker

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


def run(
    cfg: CameraConfig,
    *,
    dry_run: bool = False,
    jsonl_path: str | Path | None = None,
    annotated_video: str | Path | None = None,
    source_override: str | None = None,
    realtime: bool | None = None,
    max_frames: int | None = None,
) -> RunStats:
    """运行一次分析。异常由调用方（main）处理；本函数保证释放视频/发布器/视频写入器。"""
    started = time.monotonic()
    stats = RunStats()

    source_value = _resolve_source(cfg, source_override)
    source_type = cfg.source_type
    if source_override and "://" in source_override:
        source_type = "rtsp"
    effective_realtime = cfg.realtime if realtime is None else bool(realtime)

    source = VideoSource(
        source_value,
        source_type,
        infer_fps=cfg.inference.infer_fps,
        realtime=effective_realtime,
        rtsp_transport=cfg.rtsp_transport,
        reconnect=True,
    )
    detector = Detector(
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
    identity = IdentityRecognizer(
        cfg.resolve_path(cfg.identity.gallery_dir),
        enabled=cfg.identity.enabled,
        model_name=cfg.identity.model,
        top1_threshold=cfg.identity.top1_threshold,
        margin=cfg.identity.margin,
        min_frames=cfg.identity.min_frames,
        ema_alpha=cfg.identity.ema_alpha,
        min_box_px=cfg.identity.min_box_px,
        blur_laplacian_min=cfg.identity.blur_laplacian_min,
        device=cfg.model.device,
    )
    zone_tracker = ZoneTracker(
        cfg.zones,
        anchor=cfg.zone_rules.anchor,
        enter_confirm_s=cfg.zone_rules.enter_confirm_s,
        leave_grace_s=cfg.zone_rules.leave_grace_s,
        track_lost_s=cfg.zone_rules.track_lost_s,
        emit_leave_on_lost=cfg.zone_rules.emit_leave_on_lost,
    )
    anomalies = AnomalyEngine(cfg.anomalies)
    id_generator = EventIdGenerator(cfg.camera_id)

    jsonl_target = Path(jsonl_path) if jsonl_path else _resolve_output(cfg, cfg.output.jsonl_path)
    annotated_target = Path(annotated_video) if annotated_video else _resolve_output(cfg, cfg.output.annotated_video)
    publisher = Publisher(cfg, dry_run=dry_run, jsonl_path=jsonl_target)
    visualizer: Visualizer | None = None

    def identity_for(track_id: int) -> IdentityResult:
        return identity.result(track_id)

    def handle_zone_events(events: list[ZoneEvent]) -> None:
        for ze in events:
            ident = identity_for(ze.track_id)
            payload = build_zone_payload(cfg.camera_id, ze, identity=ident)
            publisher.publish_zone(payload)
            stats.zone_events += 1
            logger.debug(
                "ZONE %s %s track=%d cat=%s ts=%d", ze.state, ze.zone, ze.track_id, payload["cat_id"], ze.ts_ms
            )
            if visualizer is not None:
                visualizer.set_banner(f"ZONE {ze.state.upper()} {ze.zone} track#{ze.track_id}", ze.ts_ms)
            if ze.state == "leave" and cfg.feeding.enabled:
                event_type = cfg.feeding.zones.get(ze.zone)
                dwell = ze.dwell_s if ze.dwell_s is not None else 0.0
                if event_type and dwell >= cfg.feeding.min_dwell_s:
                    ev = build_feeding_payload(
                        cfg.camera_id,
                        ze,
                        event_type,
                        ident,
                        id_generator=id_generator,
                        min_dwell_s=cfg.feeding.min_dwell_s,
                        confidence_weight=cfg.feeding.confidence_weight,
                    )
                    publisher.publish_event(ev)
                    stats.events += 1
                    stats.event_types[ev["event_type"]] = stats.event_types.get(ev["event_type"], 0) + 1
                    logger.info(
                        "EVENT %s id=%s track=%d cat=%s identity=%s dwell=%.2fs closed_by=%s",
                        ev["event_type"],
                        ev["event_id"],
                        ze.track_id,
                        ev["cat_id"],
                        ev["identity"],
                        dwell,
                        ze.reason,
                    )
                    if visualizer is not None:
                        visualizer.set_banner(f"EVENT {ev['event_type']} ({ev['cat_id']})", ze.ts_ms)

    last_packet: FramePacket | None = None
    try:
        for packet in source.frames():
            last_packet = packet
            ts_ms = packet.ts_ms
            frame = packet.frame
            height, width = frame.shape[:2]

            detections = detector.track(frame)
            observations = [
                Observation(track_id=int(d.track_id), bbox=d.bbox, confidence=d.confidence)
                for d in detections
                if d.track_id is not None
            ]
            stats.detections += len(observations)

            identity.update(frame, observations, ts_ms)

            zone_events = zone_tracker.update(ts_ms, observations, (width, height))
            handle_zone_events(zone_events)

            rule_events = anomalies.update(ts_ms, observations, (width, height), zone_events)
            for rule_event in rule_events:
                ev = build_anomaly_payload(
                    cfg.camera_id,
                    rule_event,
                    identity_lookup=identity_for,
                    id_generator=id_generator,
                )
                publisher.publish_event(ev)
                stats.events += 1
                stats.event_types[ev["event_type"]] = stats.event_types.get(ev["event_type"], 0) + 1
                logger.info(
                    "EVENT %s id=%s tracks=%s cat=%s ts=%d",
                    ev["event_type"],
                    ev["event_id"],
                    rule_event.track_ids,
                    ev["cat_id"],
                    ev["ts_ms"],
                )
                if visualizer is not None:
                    visualizer.set_banner(f"EVENT {ev['event_type']} (需关注)", rule_event.ts_ms)

            if annotated_target is not None:
                if visualizer is None:
                    visualizer = Visualizer(annotated_target, cfg.inference.infer_fps, (width, height))
                identities_now = {o.track_id: identity.result(o.track_id) for o in observations}
                canvas = visualizer.draw(
                    frame,
                    ts_ms=ts_ms,
                    observations=observations,
                    identities=identities_now,
                    zones=cfg.zones,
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

        # 视频/流正常结束：关闭仍激活的区域停留（reason=eos），避免丢失结尾事件
        if last_packet is not None:
            handle_zone_events(zone_tracker.flush(last_packet.ts_ms))
    finally:
        if visualizer is not None:
            visualizer.close()
        publisher.close()
        stats.elapsed_s = time.monotonic() - started
        logger.info("运行结束: %s", stats.as_dict())

    return stats
