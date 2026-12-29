"""FFmpeg `-progress pipe:1` parser with the verified dual-metric health check.

Mirrors the real legacy Pi launcher `Progress.update` semantics:
- only `frame` and `out_time_us` advancing (strictly increasing) count as progress;
- health means both processes alive + progress age < timeout (legacy: 8s);
- a stream with no progress (`age()` infinite) is NOT healthy.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class Progress:
    frame: int = 0
    out_time_us: int = 0
    out_time_ms: int = 0
    fps: float | None = None
    speed: str = ""
    last_update_monotonic: float | None = None
    updates: int = 0
    last_frame_change: float | None = None
    last_out_time_change: float | None = None
    values: dict[str, int] = field(default_factory=lambda: {"frame": 0, "out_time_us": 0})
    _last_frame_value: int = field(default=0, repr=False)
    _last_out_time_value: int = field(default=0, repr=False)

    def update(self, key: str, value: str | None = None, *, now: float | None = None) -> bool:
        """Apply one progress `key=value` line (or key/value args); return True if progress advanced."""
        if value is None:
            text = str(key).strip()
            if "=" not in text:
                return False
            key, value = text.split("=", 1)
        key = str(key).strip()
        raw = str(value).strip()
        timestamp = time.monotonic() if now is None else float(now)
        if key in self.values:
            try:
                number = int(float(raw))
            except (TypeError, ValueError):
                return False
            # Legacy Progress.update only accepts strictly increasing values.
            if number <= self.values.get(key, 0):
                return False
            self.values[key] = number
            if key == "frame":
                self.frame = number
                self._last_frame_value = number
                self.last_frame_change = timestamp
            else:
                self.out_time_us = number
                self._last_out_time_value = number
                self.last_out_time_change = timestamp
            self.last_update_monotonic = timestamp
            self.updates += 1
            return True
        if key == "out_time_ms":
            try:
                self.out_time_ms = int(float(raw))
            except (TypeError, ValueError):
                pass
        elif key == "fps":
            try:
                if "/" in raw:
                    numerator, denominator = raw.split("/", 1)
                    self.fps = float(numerator) / max(1.0, float(denominator))
                else:
                    self.fps = float(raw)
            except (TypeError, ValueError, ZeroDivisionError):
                pass
        elif key == "speed":
            self.speed = raw
        return False

    def feed_lines(self, lines, *, now_fn=time.monotonic) -> int:
        """Feed ffmpeg progress lines; returns number of advancing updates."""
        updates = 0
        for raw in lines:
            parsed = parse_progress_line(raw)
            if parsed is None:
                continue
            key, value = parsed
            if self.update(key, value, now=now_fn()):
                updates += 1
        return updates

    def has_any_progress(self) -> bool:
        """Both metric families count as progress (frame OR out_time_us > 0)."""
        return self.frame > 0 or self.out_time_us > 0 or self.out_time_ms > 0

    def age(self, *, now: float | None = None) -> float:
        if self.last_update_monotonic is None:
            return float("inf")
        timestamp = time.monotonic() if now is None else float(now)
        return max(0.0, timestamp - self.last_update_monotonic)

    def healthy(self, *, now: float | None = None, timeout_s: float = 8.0) -> bool:
        if not self.has_any_progress() or self.last_update_monotonic is None:
            return False
        return self.age(now=now) < timeout_s

    def stalled(self, *, now: float | None = None, timeout_s: float = 8.0) -> bool:
        if self.last_update_monotonic is None:
            return False
        return self.age(now=now) >= timeout_s

    def as_dict(self) -> dict[str, object]:
        return {
            "frame": self.frame,
            "out_time_us": self.out_time_us,
            "out_time_ms": self.out_time_ms,
            "fps": self.fps,
            "speed": self.speed,
            "updates": self.updates,
            "has_any_progress": self.has_any_progress(),
        }


def parse_progress_line(line: str) -> tuple[str, str] | None:
    """Parse one `key=value` ffmpeg progress line; ignore non-progress output."""
    text = str(line).strip()
    if not text or "=" not in text:
        return None
    key, value = text.split("=", 1)
    key = key.strip()
    value = value.strip()
    if not key or key == "progress":
        return None
    if value in {"", "N/A"}:
        return None
    return key, value


def progress_healthy(progress: Progress, *, now: float | None = None, timeout_s: float = 8.0) -> bool:
    """Compatibility helper mirroring the verified launcher Progress.update check."""
    return progress.healthy(now=now, timeout_s=timeout_s)
