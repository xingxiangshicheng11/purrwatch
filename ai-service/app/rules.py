"""异常规则引擎（疑似/需关注，不作为疾病诊断）。

规则：
- zone_intrusion     进入禁入区并停留 >= min_dwell_s
- prolonged_stay     疑似被困：在小范围内停留 >= duration_s
- cat_conflict       多猫明显冲突：>=2 只猫距离很近且速度超阈值持续 duration_s
- abnormal_activity  异常剧烈活动：单只猫速度持续超阈值 duration_s

所有阈值来自 YAML，带冷却时间；速度/距离均按画面宽度归一化，单位为“画面宽度/秒”与“画面宽度”。
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any, Iterable, Sequence

from .config import AnomaliesConfig
from .zones import Observation, ZoneEvent

logger = logging.getLogger(__name__)


@dataclass
class RuleEvent:
    event_type: str
    ts_ms: int
    start_ts_ms: int
    end_ts_ms: int
    confidence: float
    track_ids: list[int]
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class _TrackMotion:
    last_ts: int
    last_center: tuple[float, float]  # 归一化（x/宽, y/宽），各向同性
    speed: float = 0.0
    confidence: float = 0.0
    last_seen_ts: int = 0
    stay_anchor: tuple[float, float] | None = None
    stay_start_ts: int | None = None
    fast_start_ts: int | None = None


class AnomalyEngine:
    def __init__(self, cfg: AnomaliesConfig, *, stale_ms: int = 5000, reacquire_ms: int = 1500) -> None:
        self.cfg = cfg
        self.cooldown_ms = int(round(cfg.cooldown_s * 1000))
        self.stale_ms = stale_ms
        self.reacquire_ms = reacquire_ms

        self._tracks: dict[int, _TrackMotion] = {}
        self._intrusion_start: dict[tuple[int, str], int] = {}
        self._intrusion_reported: set[tuple[int, str]] = set()
        self._conflict_start_ts: int | None = None
        self._last_emit: dict[tuple[str, str], int] = {}

    # ------------------------------------------------------------------
    def _cooldown_ok(self, event_type: str, key: str, ts_ms: int) -> bool:
        last = self._last_emit.get((event_type, key))
        return last is None or ts_ms - last >= self.cooldown_ms

    def _mark_emit(self, event_type: str, key: str, ts_ms: int) -> None:
        self._last_emit[(event_type, key)] = ts_ms

    # ------------------------------------------------------------------
    def update(
        self,
        ts_ms: int,
        observations: Iterable[Observation],
        frame_shape: tuple[int, int],
        zone_events: Sequence[ZoneEvent] = (),
    ) -> list[RuleEvent]:
        events: list[RuleEvent] = []
        width, height = frame_shape
        observations = list(observations)
        present_ids = {o.track_id for o in observations}

        # ---- 1) 禁入区：根据区域状态机事件登记/注销 ----
        zi = self.cfg.zone_intrusion
        if zi.enabled:
            for ze in zone_events:
                if ze.zone not in zi.zones:
                    continue
                key = (ze.track_id, ze.zone)
                if ze.state == "enter":
                    self._intrusion_start[key] = ze.enter_ts_ms if ze.enter_ts_ms is not None else ze.ts_ms
                    self._intrusion_reported.discard(key)
                else:
                    self._intrusion_start.pop(key, None)
                    self._intrusion_reported.discard(key)

        # ---- 2) 逐 track 运动学与单目标规则 ----
        ps = self.cfg.prolonged_stay
        aa = self.cfg.abnormal_activity
        for obs in observations:
            tid = obs.track_id
            x1, y1, x2, y2 = obs.bbox
            cx = ((x1 + x2) / 2.0) / max(width, 1)
            cy = ((y1 + y2) / 2.0) / max(width, 1)  # 用宽度归一化 y，保持各向同性
            conf = float(obs.confidence)

            state = self._tracks.get(tid)
            if state is None:
                state = _TrackMotion(
                    last_ts=ts_ms,
                    last_center=(cx, cy),
                    speed=0.0,
                    confidence=conf,
                    last_seen_ts=ts_ms,
                )
                self._tracks[tid] = state
            else:
                gap_ms = ts_ms - state.last_seen_ts
                dt_s = (ts_ms - state.last_ts) / 1000.0
                if gap_ms > self.reacquire_ms:
                    # 轨迹中断后重新出现：不把间隔时间计入速度，避免瞬移假象
                    state.speed = 0.0
                    state.fast_start_ts = None
                elif dt_s > 0:
                    dist = math.hypot(cx - state.last_center[0], cy - state.last_center[1])
                    inst_speed = dist / dt_s
                    state.speed = 0.5 * inst_speed + 0.5 * state.speed
                state.last_ts = ts_ms
                state.last_center = (cx, cy)
                state.last_seen_ts = ts_ms
                state.confidence = conf

            if ps.enabled:
                if (
                    state.stay_anchor is None
                    or math.hypot(cx - state.stay_anchor[0], cy - state.stay_anchor[1]) > ps.radius_norm
                ):
                    state.stay_anchor = (cx, cy)
                    state.stay_start_ts = ts_ms
                if (
                    state.stay_start_ts is not None
                    and ts_ms - state.stay_start_ts >= ps.duration_s * 1000
                    and self._cooldown_ok("prolonged_stay", str(tid), ts_ms)
                ):
                    events.append(
                        RuleEvent(
                            event_type="prolonged_stay",
                            ts_ms=ts_ms,
                            start_ts_ms=state.stay_start_ts,
                            end_ts_ms=ts_ms,
                            confidence=round(conf, 3),
                            track_ids=[tid],
                            meta={
                                "duration_s": round((ts_ms - state.stay_start_ts) / 1000.0, 1),
                                "radius_norm": ps.radius_norm,
                            },
                        )
                    )
                    self._mark_emit("prolonged_stay", str(tid), ts_ms)
                    logger.info("rule prolonged_stay: track=%d ts=%d", tid, ts_ms)
                    state.stay_anchor = (cx, cy)
                    state.stay_start_ts = ts_ms

            if aa.enabled:
                if state.speed >= aa.speed_norm:
                    if state.fast_start_ts is None:
                        state.fast_start_ts = ts_ms
                    if ts_ms - state.fast_start_ts >= aa.duration_s * 1000 and self._cooldown_ok(
                        "abnormal_activity", str(tid), ts_ms
                    ):
                        events.append(
                            RuleEvent(
                                event_type="abnormal_activity",
                                ts_ms=ts_ms,
                                start_ts_ms=state.fast_start_ts,
                                end_ts_ms=ts_ms,
                                confidence=round(conf, 3),
                                track_ids=[tid],
                                meta={
                                    "speed_norm": round(state.speed, 3),
                                    "threshold": aa.speed_norm,
                                    "duration_s": round((ts_ms - state.fast_start_ts) / 1000.0, 2),
                                },
                            )
                        )
                        self._mark_emit("abnormal_activity", str(tid), ts_ms)
                        logger.info("rule abnormal_activity: track=%d ts=%d speed=%.3f", tid, ts_ms, state.speed)
                        state.fast_start_ts = ts_ms
                else:
                    state.fast_start_ts = None

        # ---- 3) 禁入区事件：停留达到 min_dwell_s 时立即上报（不等离开，及时提醒）----
        if zi.enabled:
            for key, start_ts in list(self._intrusion_start.items()):
                tid, zone = key
                if key in self._intrusion_reported:
                    continue
                if ts_ms - start_ts >= zi.min_dwell_s * 1000 and self._cooldown_ok("zone_intrusion", zone, ts_ms):
                    state = self._tracks.get(tid)
                    conf = state.confidence if state is not None else 0.8
                    events.append(
                        RuleEvent(
                            event_type="zone_intrusion",
                            ts_ms=ts_ms,
                            start_ts_ms=start_ts,
                            end_ts_ms=ts_ms,
                            confidence=round(conf, 3),
                            track_ids=[tid],
                            meta={
                                "zone": zone,
                                "duration_s": round((ts_ms - start_ts) / 1000.0, 2),
                                "min_dwell_s": zi.min_dwell_s,
                            },
                        )
                    )
                    self._intrusion_reported.add(key)
                    self._mark_emit("zone_intrusion", zone, ts_ms)
                    logger.info("rule zone_intrusion: track=%d zone=%s ts=%d", tid, zone, ts_ms)

        # ---- 4) 多猫冲突 ----
        cc = self.cfg.cat_conflict
        if cc.enabled and len(observations) >= cc.min_cats:
            close_pairs: list[dict[str, Any]] = []
            involved: set[int] = set()
            for a, b in combinations(present_ids, 2):
                sa = self._tracks.get(a)
                sb = self._tracks.get(b)
                if sa is None or sb is None:
                    continue
                dist = math.hypot(sa.last_center[0] - sb.last_center[0], sa.last_center[1] - sb.last_center[1])
                if dist <= cc.max_centroid_dist_norm and max(sa.speed, sb.speed) >= cc.min_speed_norm:
                    close_pairs.append({"a": a, "b": b, "dist_norm": round(dist, 3)})
                    involved.update((a, b))
            if close_pairs:
                if self._conflict_start_ts is None:
                    self._conflict_start_ts = ts_ms
                if ts_ms - self._conflict_start_ts >= cc.duration_s * 1000 and self._cooldown_ok(
                    "cat_conflict", "global", ts_ms
                ):
                    conf = sum(self._tracks[t].confidence for t in involved) / max(len(involved), 1)
                    events.append(
                        RuleEvent(
                            event_type="cat_conflict",
                            ts_ms=ts_ms,
                            start_ts_ms=self._conflict_start_ts,
                            end_ts_ms=ts_ms,
                            confidence=round(conf, 3),
                            track_ids=sorted(involved),
                            meta={
                                "pairs": close_pairs,
                                "duration_s": round((ts_ms - self._conflict_start_ts) / 1000.0, 2),
                                "min_speed_norm": cc.min_speed_norm,
                            },
                        )
                    )
                    self._mark_emit("cat_conflict", "global", ts_ms)
                    logger.info("rule cat_conflict: tracks=%s ts=%d", sorted(involved), ts_ms)
                    self._conflict_start_ts = ts_ms
            else:
                self._conflict_start_ts = None
        else:
            self._conflict_start_ts = None

        # ---- 5) 清理长时间未出现的轨迹 ----
        for tid in [
            t for t, st in self._tracks.items() if t not in present_ids and ts_ms - st.last_seen_ts > self.stale_ms
        ]:
            self._tracks.pop(tid, None)
            for key in [k for k in self._intrusion_start if k[0] == tid]:
                self._intrusion_start.pop(key, None)
                self._intrusion_reported.discard(key)

        return events

    def reset(self) -> None:
        self._tracks.clear()
        self._intrusion_start.clear()
        self._intrusion_reported.clear()
        self._conflict_start_ts = None
        self._last_emit.clear()
