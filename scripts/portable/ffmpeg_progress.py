"""FFmpeg `-progress pipe:1` parser with the verified dual-metric health check.

The real Pi launcher fix must keep checking BOTH `frame` and `out_time_us`:
a stream is progressing when either counter advances; no progress for longer
than the timeout means the ffmpeg process is stalled and should be restarted.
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
    _last_frame_value: int = field(default=0, repr=False)
    _last_out_time_value: int = field(default=0, repr=False)

    def update(self, key: str, value: str, *, now: float | None = None) -> bool:
        """Apply one progress key/value; return True when a progress metric changed."""
        timestamp = time.monotonic() if now is None else float(now)
        changed = False
        if key == "frame":
            try:
                number = int(float(value))
            except (TypeError, ValueError):
                return False
            if number != self._last_frame_value:
                self.frame = number
                self._last_frame_value = number
                self.last_frame_change = timestamp
                changed = True
        elif key == "out_time_us":
            try:
                number = int(float(value))
            except (TypeError, ValueError):
                return False
            if number != self._last_out_time_value:
                self.out_time_us = number
                self._last_out_time_value = number
                self.last_out_time_change = timestamp
                changed = True
        elif key == "out_time_ms":
            try:
                self.out_time_ms = int(float(value))
            except (TypeError, ValueError):
                return False
        elif key == "fps":
            try:
                if "/" in value:
                    numerator, denominator = value.split("/", 1)
                    self.fps = float(numerator) / max(1.0, float(denominator))
                else:
                    self.fps = float(value)
            except (TypeError, ValueError, ZeroDivisionError):
                pass
        elif key == "speed":
            self.speed = value.strip()
        if changed:
            self.last_update_monotonic = timestamp
            self.updates += 1
        return changed

    def feed_lines(self, lines, *, now_fn=time.monotonic) -> int:
        """Feed ffmpeg progress lines; returns number of changed updates."""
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

    def healthy(self, *, now: float | None = None, timeout_s: float = 20.0) -> bool:
        if not self.has_any_progress() or self.last_update_monotonic is None:
            return False
        timestamp = time.monotonic() if now is None else float(now)
        return timestamp - self.last_update_monotonic <= timeout_s

    def stalled(self, *, now: float | None = None, timeout_s: float = 20.0) -> bool:
        if self.last_update_monotonic is None:
            return False
        timestamp = time.monotonic() if now is None else float(now)
        return timestamp - self.last_update_monotonic > timeout_s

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


def progress_healthy(progress: Progress, *, now: float | None = None, timeout_s: float = 20.0) -> bool:
    """Compatibility helper mirroring the verified launcher Progress.update check."""
    return progress.healthy(now=now, timeout_s=timeout_s)
