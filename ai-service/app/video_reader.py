"""本地视频逐帧读取（MP4 / AVI）。

与 `sources.py` 的抽帧 / RTSP 源不同，本模块面向逐帧检测跟踪场景：
读取每一帧，提供宽高、FPS、帧数等元数据，并确保资源可释放。
"""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Iterator

SUPPORTED_VIDEO_EXTENSIONS = frozenset({".mp4", ".avi"})


class VideoOpenError(RuntimeError):
    """视频路径无效、格式不支持或无法读取元数据。"""


class VideoReader:
    """本地视频逐帧读取器，支持上下文管理器与幂等 `close()`。"""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.width = 0
        self.height = 0
        self.fps = 0.0
        self.frame_count = 0
        self._capture: Any = None
        self._released = False
        self._validate_path()
        self._open()

    def _validate_path(self) -> None:
        if self.path.suffix.lower() not in SUPPORTED_VIDEO_EXTENSIONS:
            supported = "/".join(sorted(ext.lstrip(".").upper() for ext in SUPPORTED_VIDEO_EXTENSIONS))
            raise VideoOpenError(f"不支持的视频格式（仅支持 {supported}）: {self.path}")
        if not self.path.is_file():
            raise VideoOpenError(f"视频文件不存在: {self.path}")

    def _open(self) -> None:
        try:
            import cv2
        except ImportError as exc:  # pragma: no cover - 环境缺依赖时给出明确提示
            raise VideoOpenError("OpenCV 未安装，请先安装 ai-service/requirements-heavy.txt") from exc

        capture = cv2.VideoCapture(str(self.path))
        if not capture.isOpened():
            capture.release()
            raise VideoOpenError(f"无法打开视频文件: {self.path}")

        width = int(round(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0.0))
        height = int(round(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0.0))
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(round(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0))

        if width <= 0 or height <= 0 or not math.isfinite(fps) or fps <= 0 or frame_count <= 0:
            capture.release()
            raise VideoOpenError(
                f"无法读取有效的视频元数据（宽={width}, 高={height}, FPS={fps}, 帧数={frame_count}）: {self.path}"
            )

        self._capture = capture
        self.width = width
        self.height = height
        self.fps = fps
        self.frame_count = frame_count

    @property
    def is_released(self) -> bool:
        return self._released

    def read(self) -> Any | None:
        """读取下一帧（BGR ndarray）；读到结尾或已释放时返回 None。"""
        if self._released or self._capture is None:
            return None
        ok, frame = self._capture.read()
        if not ok or frame is None:
            return None
        return frame

    def frames(self) -> Iterator[Any]:
        """逐帧迭代；迭代耗尽或生成器关闭时自动释放视频资源。"""
        try:
            while True:
                frame = self.read()
                if frame is None:
                    break
                yield frame
        finally:
            self.close()

    def close(self) -> None:
        """释放 VideoCapture；重复调用安全。"""
        if self._released:
            return
        self._released = True
        if self._capture is not None:
            try:
                self._capture.release()
            finally:
                self._capture = None

    def __enter__(self) -> VideoReader:
        return self

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.close()
