"""独立视频跟踪可视化：检测框、类别、置信度、Track ID、帧号、FPS。

绘图风格复用 `visualize.py` 的实心标签底 + 清晰文字思路，但不引入 ROI / 身份 /
事件等业务依赖，也不修改原有 `visualize.py`。
"""

from __future__ import annotations

import logging
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

from .tracker import TrackedObject

logger = logging.getLogger(__name__)

DEFAULT_WINDOW_NAME = "PurrWatch - YOLO26n + ByteTrack"
MAX_DISPLAY_WIDTH = 1280
MAX_DISPLAY_HEIGHT = 800
BOX_COLOR = (0, 220, 255)  # BGR
TEXT_COLOR = (20, 20, 20)
HUD_COLOR = (255, 255, 255)
HUD_BG_COLOR = (20, 20, 20)
ROI_ZONE_COLORS = {
    "food": (60, 200, 60),
    "water": (230, 150, 40),
    "forbidden": (50, 50, 230),
}
DEFAULT_ROI_COLOR = (180, 180, 180)


class TrackingVisualizer:
    """绘制跟踪标注，并可选写视频 / 显示实时窗口。"""

    def __init__(
        self,
        *,
        fps: float,
        frame_size: tuple[int, int],
        output_path: str | Path | None = None,
        show: bool = False,
        save: bool = False,
        line_width: int = 2,
        show_fps: bool = True,
        show_frame_index: bool = True,
        window_name: str = DEFAULT_WINDOW_NAME,
        zones: Mapping[str, Sequence[tuple[float, float]]] | None = None,
        zone_labels: Mapping[str, str] | None = None,
        zone_colors: Mapping[str, tuple[int, int, int]] | None = None,
        show_zones: bool = True,
    ) -> None:
        import cv2

        width, height = frame_size
        if width <= 0 or height <= 0:
            raise ValueError(f"frame_size 必须为正数: {frame_size}")
        if not math.isfinite(float(fps)) or fps <= 0:
            raise ValueError(f"fps 必须 > 0: {fps}")
        if int(line_width) < 1:
            raise ValueError(f"line_width 必须 >= 1: {line_width}")

        self._cv2 = cv2
        self.fps = float(fps)
        self.frame_size = (int(width), int(height))
        self.show = bool(show)
        self.save = bool(save)
        self.line_width = int(line_width)
        self.show_fps = bool(show_fps)
        self.show_frame_index = bool(show_frame_index)
        self.window_name = window_name
        self.output_path = Path(output_path) if output_path else None
        self.zones = {
            str(name): tuple((float(x), float(y)) for x, y in polygon) for name, polygon in (zones or {}).items()
        }
        self.zone_labels = {str(k): str(v) for k, v in (zone_labels or {}).items()}
        self.zone_colors = {str(k): tuple(int(c) for c in color) for k, color in (zone_colors or {}).items()}
        self.show_zones = bool(show_zones)
        self.frames_written = 0
        self._writer: Any = None
        self._window_created = False
        self._closed = False

        if self.save:
            if self.output_path is None:
                raise ValueError("save=True 时必须提供 output_path")
            suffix = self.output_path.suffix.lower()
            fourcc = {".mp4": "mp4v", ".avi": "MJPG"}.get(suffix)
            if fourcc is None:
                raise ValueError(f"输出视频仅支持 .mp4 / .avi: {self.output_path}")
            self.output_path.parent.mkdir(parents=True, exist_ok=True)
            writer = cv2.VideoWriter(
                str(self.output_path),
                cv2.VideoWriter_fourcc(*fourcc),
                self.fps,
                self.frame_size,
            )
            if not writer.isOpened():
                writer.release()
                raise RuntimeError(f"无法创建输出视频: {self.output_path}")
            self._writer = writer

        if self.show:
            cv2.namedWindow(self.window_name, cv2.WINDOW_NORMAL)
            self._window_created = True
            display_w, display_h = self._display_size()
            cv2.resizeWindow(self.window_name, display_w, display_h)

    def _display_size(self) -> tuple[int, int]:
        width, height = self.frame_size
        scale = min(1.0, MAX_DISPLAY_WIDTH / width, MAX_DISPLAY_HEIGHT / height)
        return max(1, int(round(width * scale))), max(1, int(round(height * scale)))

    def draw(
        self,
        frame: Any,
        objects: Sequence[TrackedObject],
        *,
        frame_index: int,
        fps: float,
    ) -> Any:
        """返回绘制后的新帧（不修改输入帧）。frame_index 为 1 起始的当前帧序号。"""
        cv2 = self._cv2
        canvas = frame.copy()
        height, width = canvas.shape[:2]
        line_width = self.line_width
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = max(0.55, min(1.5, max(width, height) / 1080.0 * 0.6))
        text_thickness = max(1, line_width - 1)

        # ROI 多边形必须在检测框之前绘制；show_zones=False 或无 ROI 时跳过，保持原有输出。
        if self.show_zones and self.zones:
            import numpy as np

            for zone, polygon in self.zones.items():
                if len(polygon) < 3:
                    continue
                points = [
                    (
                        max(0, min(width - 1, int(round(x * width)))),
                        max(0, min(height - 1, int(round(y * height)))),
                    )
                    for x, y in polygon
                ]
                color = self.zone_colors.get(zone, ROI_ZONE_COLORS.get(zone, DEFAULT_ROI_COLOR))
                arr = np.array(points, dtype=np.int32).reshape((-1, 1, 2))
                cv2.polylines(canvas, [arr], isClosed=True, color=color, thickness=line_width, lineType=cv2.LINE_AA)
                label = self.zone_labels.get(zone, zone)
                if label:
                    x0, y0 = points[0]
                    label_x = min(max(0, x0 + 4), max(0, width - 1))
                    label_y = max(18, min(height - 1, y0 - 6))
                    cv2.putText(
                        canvas,
                        label,
                        (label_x, label_y),
                        font,
                        font_scale,
                        color,
                        max(1, text_thickness),
                        cv2.LINE_AA,
                    )

        for obj in objects:
            x1, y1, x2, y2 = [int(round(v)) for v in obj.bbox]
            x1 = max(0, min(width - 1, x1))
            x2 = max(0, min(width - 1, x2))
            y1 = max(0, min(height - 1, y1))
            y2 = max(0, min(height - 1, y2))
            cv2.rectangle(canvas, (x1, y1), (x2, y2), BOX_COLOR, line_width)

            track_text = f"ID:{obj.track_id}" if obj.track_id is not None else "ID:-"
            label = f"{track_text} {obj.class_name} {obj.confidence:.2f}"
            (tw, th), baseline = cv2.getTextSize(label, font, font_scale, text_thickness)
            box_w = tw + 8
            box_h = th + baseline + 8
            label_x = min(max(0, x1), max(0, width - box_w))
            label_y_top = y1 - box_h - 2
            if label_y_top < 0:
                label_y_top = min(height - box_h, y1 + 2)
            label_y_top = max(0, label_y_top)
            cv2.rectangle(canvas, (label_x, label_y_top), (label_x + box_w, label_y_top + box_h), BOX_COLOR, -1)
            cv2.putText(
                canvas,
                label,
                (label_x + 4, label_y_top + th + 4),
                font,
                font_scale,
                TEXT_COLOR,
                text_thickness,
                cv2.LINE_AA,
            )

        hud_lines: list[str] = []
        if self.show_fps:
            hud_lines.append(f"FPS: {fps:.1f}")
        if self.show_frame_index:
            hud_lines.append(f"Frame: {int(frame_index)}")
        if hud_lines:
            y = 8
            for text in reversed(hud_lines):
                (tw, th), baseline = cv2.getTextSize(text, font, font_scale, text_thickness)
                cv2.rectangle(canvas, (6, y), (6 + tw + 10, y + th + baseline + 8), HUD_BG_COLOR, -1)
                cv2.putText(
                    canvas,
                    text,
                    (11, y + th + 4),
                    font,
                    font_scale,
                    HUD_COLOR,
                    text_thickness,
                    cv2.LINE_AA,
                )
                y += th + baseline + 12

        return canvas

    def write(self, frame: Any) -> None:
        """写入标注帧；未启用保存时为空操作。"""
        if self._writer is not None:
            self._writer.write(frame)
            self.frames_written += 1

    def show_frame(self, frame: Any) -> None:
        """显示标注帧；窗口较小时不缩放，较大时仅缩放显示副本（不影响保存视频）。"""
        if not self.show or not self._window_created:
            return
        cv2 = self._cv2
        height, width = frame.shape[:2]
        display_w, display_h = self._display_size()
        if (display_w, display_h) != (width, height):
            frame = cv2.resize(frame, (display_w, display_h), interpolation=cv2.INTER_AREA)
        cv2.imshow(self.window_name, frame)

    def wait_key(self, delay_ms: int = 1) -> int:
        """等待键盘输入并返回低 8 位键值；未显示窗口时返回 -1。"""
        if not self.show or not self._window_created:
            return -1
        return int(self._cv2.waitKey(max(1, int(delay_ms)))) & 0xFF

    def close(self) -> None:
        """释放视频写入器并关闭本工具的窗口；重复调用安全。"""
        if self._closed:
            return
        self._closed = True
        try:
            if self._writer is not None:
                self._writer.release()
                self._writer = None
                logger.info("跟踪标注视频已输出: %s（%d 帧）", self.output_path, self.frames_written)
        finally:
            if self._window_created:
                try:
                    self._cv2.destroyWindow(self.window_name)
                except Exception:  # noqa: BLE001 - 窗口可能已被用户关闭
                    pass
                finally:
                    self._window_created = False

    def __enter__(self) -> TrackingVisualizer:
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()
