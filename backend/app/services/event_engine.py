from typing import Any, Optional

WATER_TIP_ZONE_DROP_G = 100.0
INACTIVITY_THRESHOLD_MS = 6 * 3600 * 1000
ACTIVITY_DROP_THRESHOLD_RATIO = 0.5
ACTIVITY_CURRENT_WINDOW_MS = 24 * 3600 * 1000
ACTIVITY_BASELINE_DAYS = 7


def build_feeding_event(
    event_id: str,
    camera_id: str,
    category: str,
    start_ts_ms: int,
    end_ts_ms: int,
    weight_change_g: Optional[float],
    cat_id: Optional[str],
    identity: str = "confirmed",
    confidence: float = 0.8,
    meta: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    event_type = "suspected_eating" if category == "eating" else "suspected_drinking"
    return {
        "id": event_id,
        "camera_id": camera_id,
        "event_type": event_type,
        "category": category,
        "cat_id": cat_id or "unknown",
        "identity": identity if cat_id else "uncertain",
        "confidence": confidence,
        "start_ts_ms": start_ts_ms,
        "end_ts_ms": end_ts_ms,
        "weight_change_g": weight_change_g,
        "meta": meta or {},
    }


def should_confirm_feeding(weight_change_g: Optional[float], threshold_g: float = 3.0) -> bool:
    if weight_change_g is None:
        return False
    return weight_change_g <= -abs(threshold_g)


def detect_water_bowl_tipped(
    weight_drop_g: Optional[float],
    zone_event: bool = False,
    threshold_g: float = 200.0,
) -> bool:
    if weight_drop_g is None:
        return False
    if weight_drop_g <= -abs(threshold_g):
        return True
    return bool(zone_event and weight_drop_g <= -abs(threshold_g) * 0.5)


def detect_water_bowl_tipped_in_zone(
    weight_drop_g: Optional[float],
    threshold_g: float = WATER_TIP_ZONE_DROP_G,
) -> bool:
    if weight_drop_g is None:
        return False
    return weight_drop_g <= -abs(threshold_g)


def detect_inactivity(
    last_activity_ts_ms: Optional[int],
    now_ms: int,
    threshold_ms: int,
) -> bool:
    if last_activity_ts_ms is None:
        return False
    return (now_ms - last_activity_ts_ms) >= threshold_ms


def detect_activity_drop(
    current_count: int,
    baseline_count: float,
    threshold_ratio: float = ACTIVITY_DROP_THRESHOLD_RATIO,
) -> bool:
    if baseline_count <= 0:
        return False
    return current_count <= baseline_count * (1.0 - threshold_ratio)
