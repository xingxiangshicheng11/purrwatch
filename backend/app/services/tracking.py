import copy
import threading
import time
from typing import Any

TRACKING_STALE_MS = 3000

_latest: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def _now_ms() -> int:
    return int(time.time() * 1000)


def set_latest_tracking(camera_id: str, payload: dict[str, Any]) -> None:
    with _lock:
        _latest[camera_id] = copy.deepcopy(payload)


def get_latest_tracking(camera_id: str, now_ms: int | None = None) -> dict[str, Any] | None:
    with _lock:
        state = _latest.get(camera_id)
    if state is None:
        return None
    snapshot = copy.deepcopy(state)
    now = int(now_ms if now_ms is not None else _now_ms())
    ts_ms = snapshot.get("ts_ms")
    stale = ts_ms is None or now - int(ts_ms) > TRACKING_STALE_MS
    snapshot["stale"] = stale
    if stale:
        snapshot["detections"] = []
    return snapshot


def clear_latest_tracking(camera_id: str) -> None:
    with _lock:
        _latest.pop(camera_id, None)
