"""Validate backend rectangular ROI payloads before handing them to frame loop."""

import math
import threading

from .config import ALLOWED_ZONES


def parse_roi(payload, camera_id):
    if not isinstance(payload, dict) or payload.get("camera_id") != camera_id:
        raise ValueError("ROI camera mismatch")
    version = payload.get("updated_ts_ms")
    if type(version) is not int or version < 0:
        raise ValueError("invalid ROI revision")
    zones = payload.get("zones")
    if not isinstance(zones, dict) or set(zones) - ALLOWED_ZONES:
        raise ValueError("invalid ROI zones")
    polygons = {}
    for name, rect in zones.items():
        if rect == []:
            continue
        rects = (
            rect if name == "forbidden" and isinstance(rect, list) and rect and isinstance(rect[0], list) else [rect]
        )
        converted = []
        for item in rects:
            if (
                not isinstance(item, list)
                or len(item) != 4
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in item)
            ):
                raise ValueError("invalid ROI rectangle")
            x, y, w, h = item
            if min(x, y) < 0 or w <= 0 or h <= 0 or x + w > 1 + 1e-9 or y + h > 1 + 1e-9:
                raise ValueError("ROI outside image")
            right, bottom = min(1.0, x + w), min(1.0, y + h)
            converted.append([(x, y), (right, y), (right, bottom), (x, bottom)])
        polygons[name] = converted[0] if len(converted) == 1 else converted
    return version, polygons


class RoiMailbox:
    def __init__(self, camera_id):
        self.camera_id = camera_id
        self._lock = threading.Lock()
        self._version = -1
        self._pending = None

    def offer(self, payload):
        version, zones = parse_roi(payload, self.camera_id)
        with self._lock:
            if version <= self._version:
                return False
            self._version = version
            self._pending = (version, zones)
            return True

    def take(self):
        with self._lock:
            value, self._pending = self._pending, None
            return value
