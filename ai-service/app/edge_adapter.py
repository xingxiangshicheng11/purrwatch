"""P1 shared, identity-free frame -> MQTT contract (desktop and Pi)."""

from __future__ import annotations

import math
import uuid
from typing import Iterable

from .config import CameraConfig
from .events import EventIdGenerator, build_anomaly_payload, build_feeding_payload, build_zone_payload
from .identity import DEFAULT_UNKNOWN
from .rules import AnomalyEngine
from .zones import Observation, ZoneEvent, ZoneTracker


def valid_observations(observations: Iterable[Observation], width: int, height: int) -> list[Observation]:
    if width <= 0 or height <= 0:
        raise ValueError("invalid frame dimensions")
    result = {}
    for obs in observations:
        try:
            x1, y1, x2, y2 = map(float, obs.bbox)
            conf = float(obs.confidence)
            tid = int(obs.track_id)
        except (TypeError, ValueError, OverflowError):
            continue
        if tid < 0 or not all(math.isfinite(v) for v in (x1, y1, x2, y2, conf)) or not 0 <= conf <= 1:
            continue
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
        if x2 <= x1 or y2 <= y1:
            continue
        if tid not in result or result[tid].confidence < conf:
            result[tid] = Observation(tid, (x1, y1, x2, y2), conf)
    return list(result.values())


def tracking_payload(camera_id, ts_ms, observations, width, height):
    return {
        "camera_id": camera_id,
        "ts_ms": int(ts_ms),
        "frame_width": width,
        "frame_height": height,
        "detections": [
            {
                "track_id": o.track_id,
                "bbox": [
                    o.bbox[0] / width,
                    o.bbox[1] / height,
                    (o.bbox[2] - o.bbox[0]) / width,
                    (o.bbox[3] - o.bbox[1]) / height,
                ],
                "confidence": o.confidence,
                "cat_id": None,
                "identity": "uncertain",
            }
            for o in valid_observations(observations, width, height)
        ],
    }


class EdgeAdapter:
    """One instance per camera/session; MQTT callbacks never mutate rule state."""

    def __init__(self, cfg: CameraConfig, publisher, snapshot_writer=None):
        self.cfg, self.publisher = cfg, publisher
        self.snapshot_writer = snapshot_writer
        self._frame = None
        # Live mode waits for backend-owned ROI; offline tests may use local polygons.
        self.zones = dict(cfg.zones) if publisher.dry_run or not cfg.mqtt.enabled else {}
        self.tracker = self._tracker()
        self.anomalies = AnomalyEngine(cfg.anomalies)
        self.ids = EventIdGenerator(cfg.camera_id)
        self.session = uuid.uuid4().hex[:12]
        self.roi_version = -1
        self.last_ts = None
        self.zone_count = 0
        self.event_types = {}
        self._visits = {}

    def _tracker(self):
        r = self.cfg.zone_rules
        return ZoneTracker(
            self.zones,
            anchor=r.anchor,
            enter_confirm_s=r.enter_confirm_s,
            leave_grace_s=r.leave_grace_s,
            track_lost_s=r.track_lost_s,
            emit_leave_on_lost=r.emit_leave_on_lost,
        )

    def _event(self, payload):
        payload["event_id"] += "-" + self.session
        payload["cat_id"] = None
        payload["identity"] = "uncertain"
        payload["meta"]["source"] = "vision"
        if self.snapshot_writer is not None and self._frame is not None:
            if self.snapshot_writer(self._frame, payload["event_id"]):
                payload["meta"]["snapshot"] = f"storage/snapshots/{self.cfg.camera_id}/{payload['event_id']}.jpg"
        self.publisher.publish_event(payload)
        kind = payload["event_type"]
        self.event_types[kind] = self.event_types.get(kind, 0) + 1

    def _zones(self, events, *, allow_feeding=True):
        for ze in events:
            payload = build_zone_payload(self.cfg.camera_id, ze)
            payload.update(
                cat_id=None, identity="uncertain", reason=ze.reason, shared=ze.shared, session_id=self.session
            )
            self.publisher.publish_zone(payload)
            self.zone_count += 1
            event_type = self.cfg.feeding.zones.get(ze.zone)
            if not self.cfg.feeding.enabled or not event_type:
                continue
            visit = self._visits.setdefault(ze.zone, {"active": set(), "tracks": set(), "leaves": []})
            if ze.state == "enter":
                visit["active"].add(ze.track_id)
                visit["tracks"].add(ze.track_id)
                continue
            visit["active"].discard(ze.track_id)
            visit["tracks"].add(ze.track_id)
            visit["leaves"].append(ze)
            if visit["active"]:
                continue
            self._visits.pop(ze.zone, None)
            if not allow_feeding:
                continue
            leaves = visit["leaves"]
            start = min(e.enter_ts_ms if e.enter_ts_ms is not None else e.ts_ms for e in leaves)
            end = max(e.leave_ts_ms if e.leave_ts_ms is not None else e.ts_ms for e in leaves)
            dwell = (end - start) / 1000
            if dwell < self.cfg.feeding.min_dwell_s:
                continue
            shared = len(visit["tracks"]) > 1 or any(e.shared for e in leaves)
            mean = sum(e.mean_confidence if e.mean_confidence is not None else e.confidence for e in leaves) / len(
                leaves
            )
            combined = ZoneEvent(
                ze.zone, "leave", ze.track_id, ze.ts_ms, mean, start, end, dwell, mean, shared, ze.reason
            )
            event = build_feeding_payload(
                self.cfg.camera_id,
                combined,
                event_type,
                None,
                id_generator=self.ids,
                min_dwell_s=self.cfg.feeding.min_dwell_s,
                confidence_weight=self.cfg.feeding.confidence_weight,
            )
            event["meta"]["shared"] = shared
            event["meta"]["track_ids"] = sorted(visit["tracks"])
            if shared:
                event["meta"].pop("track_id", None)
            self._event(event)

    def process(self, ts_ms, observations, width, height, frame=None):
        self._frame = frame
        ts_ms = int(ts_ms)
        if self.last_ts is not None and ts_ms < self.last_ts:
            raise ValueError("frame timestamp moved backwards")
        self.last_ts = ts_ms
        update = self.publisher.take_roi()
        if update is not None:
            version, zones = update
            if version > self.roi_version:
                self.roi_version = version
                if zones != self.zones:
                    # Close backend activity records but do not fabricate feeding or
                    # intrusion events from a configuration edit.
                    events = self.tracker.flush(ts_ms)
                    for ze in events:
                        ze.reason = "roi_changed"
                    self._zones(events, allow_feeding=False)
                    self._visits.clear()
                    self.zones = zones
                    self.tracker = self._tracker()
                    self.anomalies.reset()
        obs = valid_observations(observations, width, height)
        self.publisher.publish_tracking(tracking_payload(self.cfg.camera_id, ts_ms, obs, width, height))
        zone_events = self.tracker.update(ts_ms, obs, (width, height))
        self._zones(zone_events)
        for rule in self.anomalies.update(ts_ms, obs, (width, height), zone_events):
            self._event(
                build_anomaly_payload(
                    self.cfg.camera_id, rule, identity_lookup=lambda _: DEFAULT_UNKNOWN, id_generator=self.ids
                )
            )
        return obs

    def finish(self):
        if self.last_ts is not None:
            self._zones(self.tracker.flush(self.last_ts))
