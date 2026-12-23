"""MQTT 消息体构造（契约见 docs/contracts/mqtt_topics.md）。

- 所有时间字段为 Unix epoch 毫秒 ts_ms
- 所有事件统一带“疑似/需关注”语义，不作为疾病诊断
- 本模块只构造纯 JSON 可序列化字典，不负责发送
"""

from __future__ import annotations

from typing import Any, Callable

from .identity import DEFAULT_UNKNOWN, IdentityResult
from .rules import RuleEvent
from .zones import ZoneEvent

EVENT_CATEGORY: dict[str, str] = {
    "suspected_eating": "eating",
    "suspected_drinking": "drinking",
    "zone_intrusion": "anomaly",
    "prolonged_stay": "anomaly",
    "cat_conflict": "anomaly",
    "abnormal_activity": "anomaly",
}

UNKNOWN_CAT_ID = "unknown"
IDENTITY_CONFIRMED = "confirmed"
IDENTITY_UNCERTAIN = "uncertain"


class EventIdGenerator:
    """同一毫秒内多个事件用递增序号，保证 event_id 全局唯一。"""

    def __init__(self, camera_id: str) -> None:
        self.camera_id = camera_id
        self._last_ms = -1
        self._seq = 0

    def next(self, ts_ms: int) -> str:
        ts_ms = int(ts_ms)
        if ts_ms != self._last_ms:
            self._last_ms = ts_ms
            self._seq = 0
        self._seq += 1
        return f"evt-{self.camera_id}-{ts_ms}-{self._seq:03d}"


def _resolve_identity(identity: IdentityResult | None, shared: bool, force_uncertain: bool = False) -> tuple[str, str]:
    """返回 (cat_id, identity)，保证 cat_id=unknown 时 identity 一定为 uncertain。"""
    if shared or force_uncertain or identity is None:
        return UNKNOWN_CAT_ID, IDENTITY_UNCERTAIN
    cat_id = identity.cat_id or UNKNOWN_CAT_ID
    if cat_id == UNKNOWN_CAT_ID or identity.identity != IDENTITY_CONFIRMED:
        return UNKNOWN_CAT_ID, IDENTITY_UNCERTAIN
    return cat_id, IDENTITY_CONFIRMED


def build_zone_payload(
    camera_id: str,
    event: ZoneEvent,
    *,
    identity: IdentityResult | None = None,
    shared: bool | None = None,
) -> dict[str, Any]:
    """pet/ai/{camera}/zone 消息体。"""
    is_shared = event.shared if shared is None else shared
    cat_id, identity_state = _resolve_identity(identity, is_shared)
    return {
        "camera_id": camera_id,
        "ts_ms": int(event.ts_ms),
        "zone": event.zone,
        "state": event.state,
        "track_id": int(event.track_id),
        "cat_id": cat_id,
        "identity": identity_state,
        "confidence": round(float(event.confidence), 3),
    }


def feeding_confidence(event: ZoneEvent, min_dwell_s: float, confidence_weight: float) -> float:
    """进食/饮水候选置信度 = 检测均值 * w + 停留时长因子 * (1 - w)。"""
    mean_conf = event.mean_confidence if event.mean_confidence is not None else event.confidence
    dwell_s = event.dwell_s or 0.0
    dwell_factor = min(1.0, dwell_s / max(1e-6, 2.0 * max(min_dwell_s, 0.1)))
    conf = confidence_weight * mean_conf + (1.0 - confidence_weight) * dwell_factor
    return round(min(1.0, max(0.0, conf)), 3)


def build_feeding_payload(
    camera_id: str,
    event: ZoneEvent,
    event_type: str,
    identity: IdentityResult | None,
    *,
    id_generator: EventIdGenerator,
    min_dwell_s: float = 5.0,
    confidence_weight: float = 0.5,
) -> dict[str, Any]:
    """疑似进食/疑似饮水候选事件。weight_change_g 固定为 null，由后台结合称重遥测回填。"""
    if event.state != "leave":
        raise ValueError("feeding candidate event 只能在 zone leave 时生成")
    if event_type not in ("suspected_eating", "suspected_drinking"):
        raise ValueError(f"不支持的进食/饮水事件类型: {event_type}")
    cat_id, identity_state = _resolve_identity(identity, event.shared)
    start_ts = event.enter_ts_ms if event.enter_ts_ms is not None else event.ts_ms
    end_ts = event.leave_ts_ms if event.leave_ts_ms is not None else event.ts_ms
    payload: dict[str, Any] = {
        "event_id": id_generator.next(event.ts_ms),
        "camera_id": camera_id,
        "ts_ms": int(event.ts_ms),
        "event_type": event_type,
        "category": EVENT_CATEGORY[event_type],
        "cat_id": cat_id,
        "identity": identity_state,
        "confidence": feeding_confidence(event, min_dwell_s, confidence_weight),
        "start_ts_ms": int(start_ts),
        "end_ts_ms": int(end_ts),
        "weight_change_g": None,
        "meta": {
            "zone": event.zone,
            "duration_s": round(float(event.dwell_s or 0.0), 2),
            "track_id": int(event.track_id),
            "closed_by": event.reason,
        },
    }
    return payload


def build_anomaly_payload(
    camera_id: str,
    rule_event: RuleEvent,
    *,
    identity_lookup: Callable[[int], IdentityResult],
    id_generator: EventIdGenerator,
) -> dict[str, Any]:
    """异常事件（zone_intrusion / prolonged_stay / cat_conflict / abnormal_activity）。"""
    event_type = rule_event.event_type
    if event_type not in EVENT_CATEGORY or EVENT_CATEGORY[event_type] != "anomaly":
        raise ValueError(f"不是异常事件类型: {event_type}")
    track_ids = [int(t) for t in rule_event.track_ids]
    if len(track_ids) == 1:
        cat_id, identity_state = _resolve_identity(identity_lookup(track_ids[0]), shared=False)
    else:
        # 涉及多只猫的异常（如 cat_conflict）无法归属到单一档案
        cat_id, identity_state = UNKNOWN_CAT_ID, IDENTITY_UNCERTAIN
    meta: dict[str, Any] = dict(rule_event.meta)
    meta.setdefault("track_ids", track_ids)
    payload: dict[str, Any] = {
        "event_id": id_generator.next(rule_event.ts_ms),
        "camera_id": camera_id,
        "ts_ms": int(rule_event.ts_ms),
        "event_type": event_type,
        "category": "anomaly",
        "cat_id": cat_id,
        "identity": identity_state,
        "confidence": round(float(rule_event.confidence), 3),
        "start_ts_ms": int(rule_event.start_ts_ms),
        "end_ts_ms": int(rule_event.end_ts_ms),
        "weight_change_g": None,
        "meta": meta,
    }
    return payload


def normalize_identity(identity: IdentityResult | None) -> IdentityResult:
    return identity or DEFAULT_UNKNOWN
