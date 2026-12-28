"""标注视频输出：ROI、检测框、track_id、身份与最近事件横幅。"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Sequence

from .identity import IdentityResult
from .zones import Observation, zone_polygons

logger = logging.getLogger(__name__)

ZONE_COLORS = {
    "food": (60, 200, 60),
    "water": (230, 150, 40),
    "forbidden": (50, 50, 230),
}
DEFAULT_ZONE_COLOR = (180, 180, 180)
EVENT_BANNER_MS = 4000


class Visualizer:
    def __init__(self, path: str | Path, fps: float, frame_size: tuple[int, int]) -> None:
        import cv2

        self._cv2 = cv2
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        width, height = frame_size
        self.writer = cv2.VideoWriter(
            str(self.path), cv2.VideoWriter_fourcc(*"mp4v"), max(1.0, float(fps)), (int(width), int(height))
        )
        if not self.writer.isOpened():
            raise RuntimeError(f"无法创建标注视频: {self.path}")
        self._banner: str | None = None
        self._banner_ts_ms: int = 0
        self.frames_written = 0

    def set_banner(self, text: str, ts_ms: int) -> None:
        self._banner = text
        self._banner_ts_ms = int(ts_ms)

    def draw(
        self,
        frame: Any,
        *,
        ts_ms: int,
        observations: Sequence[Observation],
        identities: dict[int, IdentityResult],
        zones: dict[str, Sequence[tuple[float, float]]],
        zone_labels: Sequence[str] = (),
    ) -> Any:
        import numpy as np

        cv2 = self._cv2
        canvas = frame.copy()
        height, width = canvas.shape[:2]

        for zone, polygon in ((name, poly) for name, value in zones.items() for poly in zone_polygons(value)):
            points = [[int(round(x * width)), int(round(y * height))] for x, y in polygon]
            if len(points) < 3:
                continue
            arr = np.array(points, dtype=np.int32).reshape((-1, 1, 2))
            color = ZONE_COLORS.get(zone, DEFAULT_ZONE_COLOR)
            cv2.polylines(canvas, [arr], isClosed=True, color=color, thickness=2)
            cv2.putText(
                canvas,
                zone,
                (points[0][0] + 4, points[0][1] + 18),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                color,
                1,
                cv2.LINE_AA,
            )

        for obs in observations:
            x1, y1, x2, y2 = [int(round(v)) for v in obs.bbox]
            ident = identities.get(obs.track_id) or IdentityResult()
            color = (0, 220, 255) if ident.identity == "confirmed" else (255, 200, 0)
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
            label = f"#{obs.track_id} {ident.cat_id} {obs.confidence:.2f}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
            ty = max(th + 4, y1 - 4)
            cv2.rectangle(canvas, (x1, ty - th - 4), (x1 + tw + 4, ty + 2), color, -1)
            cv2.putText(canvas, label, (x1 + 2, ty - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (20, 20, 20), 1, cv2.LINE_AA)

        ts_text = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts_ms / 1000.0)) + f".{ts_ms % 1000:03d}"
        cv2.putText(canvas, ts_text, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)

        if self._banner and ts_ms - self._banner_ts_ms <= EVENT_BANNER_MS:
            cv2.rectangle(canvas, (0, height - 36), (width, height), (20, 20, 20), -1)
            cv2.putText(
                canvas, self._banner, (10, height - 12), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 230, 255), 1, cv2.LINE_AA
            )
        return canvas

    def write(self, frame: Any) -> None:
        self.writer.write(frame)
        self.frames_written += 1

    def close(self) -> None:
        try:
            self.writer.release()
        finally:
            logger.info("标注视频已输出: %s（%d 帧）", self.path, self.frames_written)
