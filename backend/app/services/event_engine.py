from typing import Any, Optional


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
