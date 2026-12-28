"""区域 ROI 与区域状态机。

- 多边形 ROI 使用归一化坐标（0~1），锚点默认取猫框底边中点（bottom_center）
- 进入需连续在区域内达到 enter_confirm_s；离开需离开区域超过 leave_grace_s，防抖
- 同一区域同时出现 >=2 只猫时，相关事件标记 shared=True，身份一律视为不确定
- 同时保留旧版矩形工具函数，兼容 demo / 旧调用方
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Iterable, Sequence

logger = logging.getLogger(__name__)

Point = tuple[float, float]
Rect = tuple[float, float, float, float]
Polygon = Sequence[Point]


# ---------------------------------------------------------------------------
# 旧版矩形工具（向后兼容）
# ---------------------------------------------------------------------------
def point_in_rect(point: Point, rect: Rect) -> bool:
    x, y = point
    left, top, width, height = rect
    return left <= x <= left + width and top <= y <= top + height


def bbox_bottom_center(bbox: Sequence[float]) -> Point:
    x1, y1, x2, y2 = bbox[:4]
    return ((x1 + x2) / 2.0, y2)


def zone_state(previous_inside: bool, inside: bool) -> str | None:
    if inside and not previous_inside:
        return "enter"
    if previous_inside and not inside:
        return "leave"
    return None


def labels_in_zone(centers: Iterable[Point], rect: Rect) -> list[Point]:
    return [center for center in centers if point_in_rect(center, rect)]


# ---------------------------------------------------------------------------
# 多边形与锚点
# ---------------------------------------------------------------------------
def point_in_polygon(point: Point, polygon: Polygon) -> bool:
    """射线法判断点是否在多边形内（边界视为在内）。"""
    x, y = point
    n = len(polygon)
    if n < 3:
        return False
    # 边界判断：点在线段上直接返回 True
    for i in range(n):
        ax, ay = polygon[i]
        bx, by = polygon[(i + 1) % n]
        cross = (x - ax) * (by - ay) - (y - ay) * (bx - ax)
        if (
            abs(cross) <= 1e-12
            and min(ax, bx) - 1e-12 <= x <= max(ax, bx) + 1e-12
            and min(ay, by) - 1e-12 <= y <= max(ay, by) + 1e-12
        ):
            return True
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if (yi > y) != (yj > y):
            x_cross = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < x_cross:
                inside = not inside
        j = i
    return inside


def zone_polygons(value):
    """Local config has one polygon; backend forbidden ROI can have several."""
    if not value:
        return []
    return value if isinstance(value[0][0], (tuple, list)) else [value]


def polygon_area(polygon: Polygon) -> float:
    n = len(polygon)
    area = 0.0
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return abs(area) / 2.0


def anchor_point(bbox: Sequence[float], shape: tuple[int, int], anchor: str = "bottom_center") -> Point:
    """把像素 bbox 转成归一化判定点。shape 为 (width, height)。"""
    width, height = shape
    x1, y1, x2, y2 = bbox[:4]
    if anchor == "center":
        px, py = (x1 + x2) / 2.0, (y1 + y2) / 2.0
    else:
        px, py = (x1 + x2) / 2.0, y2
    return (px / width, py / height)


# ---------------------------------------------------------------------------
# 区域状态机
# ---------------------------------------------------------------------------
@dataclass
class Observation:
    """单帧内一个被跟踪目标的最小输入。"""

    track_id: int
    bbox: tuple[float, float, float, float]
    confidence: float


@dataclass
class ZoneEvent:
    zone: str
    state: str  # "enter" | "leave"
    track_id: int
    ts_ms: int
    confidence: float
    enter_ts_ms: int | None = None
    leave_ts_ms: int | None = None
    dwell_s: float | None = None
    mean_confidence: float | None = None
    shared: bool = False
    reason: str = "normal"  # normal | lost | eos


@dataclass
class _Pending:
    since: int
    conf_sum: float
    count: int
    shared: bool


@dataclass
class _Stay:
    enter_ts_ms: int
    last_inside_ts: int
    conf_sum: float
    count: int
    shared: bool


class ZoneTracker:
    """逐 track × 逐 zone 的进入/离开状态机。"""

    def __init__(
        self,
        zones: dict[str, Sequence[Point]],
        *,
        anchor: str = "bottom_center",
        enter_confirm_s: float = 0.6,
        leave_grace_s: float = 1.2,
        track_lost_s: float = 3.0,
        emit_leave_on_lost: bool = True,
    ) -> None:
        self.zones = {
            name: [[(float(x), float(y)) for x, y in poly] for poly in zone_polygons(value)]
            for name, value in zones.items()
        }
        self.anchor = anchor
        self.enter_confirm_ms = int(round(enter_confirm_s * 1000))
        self.leave_grace_ms = int(round(leave_grace_s * 1000))
        self.track_lost_ms = int(round(track_lost_s * 1000))
        self.emit_leave_on_lost = emit_leave_on_lost

        self._pending: dict[tuple[int, str], _Pending] = {}
        self._active: dict[tuple[int, str], _Stay] = {}
        self._last_seen: dict[int, int] = {}

    # ------------------------------------------------------------------
    def reset(self) -> None:
        self._pending.clear()
        self._active.clear()
        self._last_seen.clear()

    def update(self, ts_ms: int, observations: Iterable[Observation], frame_shape: tuple[int, int]) -> list[ZoneEvent]:
        """处理一帧观测，返回本帧确认的 enter/leave 事件。

        frame_shape: (width, height)，用于把像素 bbox 归一化。
        """
        events: list[ZoneEvent] = []
        obs_map = {o.track_id: o for o in observations}
        present = set(obs_map)

        # 1) 本帧每个 track 命中的区域集合
        inside: dict[int, set[str]] = {}
        for tid, obs in obs_map.items():
            point = anchor_point(obs.bbox, frame_shape, self.anchor)
            inside[tid] = {zone for zone, poly in self.zones.items() if any(point_in_polygon(point, p) for p in poly)}

        # 2) 同一区域 >=2 只猫 -> 本帧 shared
        zone_members: dict[str, list[int]] = {zone: [] for zone in self.zones}
        for tid, zones_hit in inside.items():
            for zone in zones_hit:
                zone_members[zone].append(tid)
        shared_now: dict[int, bool] = {
            tid: any(len(zone_members[z]) >= 2 for z in zones_hit) for tid, zones_hit in inside.items()
        }

        for tid in present:
            self._last_seen[tid] = ts_ms

        # 3) 处理本帧出现的 track
        for tid, obs in obs_map.items():
            conf = float(obs.confidence)
            for zone in self.zones:
                key = (tid, zone)
                if zone in inside[tid]:
                    if key in self._active:
                        stay = self._active[key]
                        stay.last_inside_ts = ts_ms
                        stay.conf_sum += conf
                        stay.count += 1
                        stay.shared = stay.shared or shared_now[tid]
                    elif key in self._pending:
                        pending = self._pending[key]
                        pending.conf_sum += conf
                        pending.count += 1
                        pending.shared = pending.shared or shared_now[tid]
                        if ts_ms - pending.since >= self.enter_confirm_ms:
                            self._pending.pop(key)
                            stay = _Stay(
                                enter_ts_ms=pending.since,
                                last_inside_ts=ts_ms,
                                conf_sum=pending.conf_sum,
                                count=pending.count,
                                shared=pending.shared,
                            )
                            self._active[key] = stay
                            events.append(
                                ZoneEvent(
                                    zone=zone,
                                    state="enter",
                                    track_id=tid,
                                    ts_ms=ts_ms,
                                    confidence=round(stay.conf_sum / stay.count, 3),
                                    enter_ts_ms=stay.enter_ts_ms,
                                    shared=stay.shared,
                                )
                            )
                            logger.info("zone enter: zone=%s track=%d ts=%d shared=%s", zone, tid, ts_ms, stay.shared)
                    else:
                        if self.enter_confirm_ms <= 0:
                            stay = _Stay(
                                enter_ts_ms=ts_ms,
                                last_inside_ts=ts_ms,
                                conf_sum=conf,
                                count=1,
                                shared=shared_now[tid],
                            )
                            self._active[key] = stay
                            events.append(
                                ZoneEvent(
                                    zone=zone,
                                    state="enter",
                                    track_id=tid,
                                    ts_ms=ts_ms,
                                    confidence=round(conf, 3),
                                    enter_ts_ms=ts_ms,
                                    shared=stay.shared,
                                )
                            )
                            logger.info("zone enter: zone=%s track=%d ts=%d shared=%s", zone, tid, ts_ms, stay.shared)
                        else:
                            self._pending[key] = _Pending(since=ts_ms, conf_sum=conf, count=1, shared=shared_now[tid])
                else:
                    # 本帧不在该区域
                    self._pending.pop(key, None)
                    stay = self._active.get(key)
                    if stay is not None and ts_ms - stay.last_inside_ts > self.leave_grace_ms:
                        self._active.pop(key)
                        events.append(self._make_leave(zone, tid, stay, ts_ms, reason="normal"))

        # 4) 本帧未出现的 track：按宽限/丢失规则收尾
        for tid, last_seen in list(self._last_seen.items()):
            if tid in present:
                continue
            # 待确认状态：离开超过宽限（或丢失）则作废，不产生 enter
            for key in [k for k in self._pending if k[0] == tid]:
                if ts_ms - self._pending[key].since > self.leave_grace_ms:
                    self._pending.pop(key, None)
            # 已确认状态：超过离开宽限则补发 leave（reason=lost）
            for key in [k for k in self._active if k[0] == tid]:
                stay = self._active[key]
                if ts_ms - stay.last_inside_ts > self.leave_grace_ms:
                    self._active.pop(key)
                    if self.emit_leave_on_lost:
                        events.append(self._make_leave(key[1], tid, stay, ts_ms, reason="lost"))
            # 轨迹彻底丢失：清理
            if ts_ms - last_seen > self.track_lost_ms:
                for key in [k for k in self._active if k[0] == tid]:
                    stay = self._active.pop(key)
                    if self.emit_leave_on_lost:
                        events.append(self._make_leave(key[1], tid, stay, ts_ms, reason="lost"))
                for key in [k for k in self._pending if k[0] == tid]:
                    self._pending.pop(key, None)
                self._last_seen.pop(tid, None)

        return events

    def _make_leave(self, zone: str, tid: int, stay: _Stay, ts_ms: int, reason: str) -> ZoneEvent:
        dwell_s = max(0.0, (ts_ms - stay.enter_ts_ms) / 1000.0)
        mean_conf = stay.conf_sum / stay.count if stay.count else 0.0
        logger.info(
            "zone leave: zone=%s track=%d ts=%d dwell=%.2fs reason=%s shared=%s",
            zone,
            tid,
            ts_ms,
            dwell_s,
            reason,
            stay.shared,
        )
        return ZoneEvent(
            zone=zone,
            state="leave",
            track_id=tid,
            ts_ms=ts_ms,
            confidence=round(mean_conf, 3),
            enter_ts_ms=stay.enter_ts_ms,
            leave_ts_ms=ts_ms,
            dwell_s=round(dwell_s, 3),
            mean_confidence=round(mean_conf, 3),
            shared=stay.shared,
            reason=reason,
        )

    def flush(self, ts_ms: int) -> list[ZoneEvent]:
        """视频/流结束时关闭所有仍处于激活状态的区域停留（reason=eos）。"""
        events: list[ZoneEvent] = []
        for key, stay in list(self._active.items()):
            events.append(self._make_leave(key[1], key[0], stay, ts_ms, reason="eos"))
        self.reset()
        return events

    # ------------------------------------------------------------------
    def active_tracks_in_zone(self) -> dict[str, set[int]]:
        """当前处于已确认停留状态的 track（调试/评测用）。"""
        result: dict[str, set[int]] = {zone: set() for zone in self.zones}
        for tid, zone in self._active:
            result.setdefault(zone, set()).add(tid)
        return result
