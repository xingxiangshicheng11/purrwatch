"""视频源抽象：本地视频文件 / RTSP 摄像头。

- 文件源：按 `infer_fps` 抽帧，时间戳从运行开始时刻起按视频 PTS 递增；
  `realtime=True` 时按原速节流（模拟实时流），离线评测可关闭。
- RTSP 源：TCP 传输，按 `infer_fps` 节流取最新帧；读流失败自动退避重连（1s → 10s）。
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

logger = logging.getLogger(__name__)


class SourceError(RuntimeError):
    """视频源无法打开或参数不合法。"""


@dataclass
class FramePacket:
    frame: Any  # numpy.ndarray (BGR)
    ts_ms: int
    frame_index: int
    position_s: float


def _open_file_capture(path: Path) -> Any:
    try:
        import cv2
    except ImportError as exc:  # pragma: no cover - 环境缺依赖时给出明确提示
        raise SourceError("OpenCV 未安装，请先安装 ai-service/requirements-heavy.txt") from exc
    if not path.is_file():
        raise SourceError(f"视频文件不存在: {path}")
    capture = cv2.VideoCapture(str(path))
    if not capture.isOpened():
        raise SourceError(f"无法打开视频文件: {path}")
    return capture


def _open_rtsp_capture(url: str, transport: str = "tcp") -> Any:
    try:
        import cv2
    except ImportError as exc:  # pragma: no cover
        raise SourceError("OpenCV 未安装，请先安装 ai-service/requirements-heavy.txt") from exc
    # 必须在创建 VideoCapture 前设置 FFmpeg 选项，强制 TCP 降低花屏/断流概率
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = f"rtsp_transport;{transport}"
    capture = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
    try:
        capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:  # noqa: BLE001 - 某些后端不支持该属性
        pass
    return capture


class VideoSource:
    """统一视频帧迭代器，产出 FramePacket。"""

    def __init__(
        self,
        source: str,
        source_type: str = "file",
        *,
        infer_fps: float = 3.0,
        realtime: bool = True,
        rtsp_transport: str = "tcp",
        reconnect: bool = True,
        max_reconnect: int | None = None,
        base_epoch_ms: int | None = None,
    ) -> None:
        if source_type not in {"file", "rtsp"}:
            raise SourceError(f"不支持的 source_type: {source_type}")
        if infer_fps <= 0:
            raise SourceError("infer_fps 必须 > 0")
        self.source = source
        self.source_type = source_type
        self.infer_fps = float(infer_fps)
        self.realtime = bool(realtime)
        self.rtsp_transport = rtsp_transport
        self.reconnect = bool(reconnect)
        self.max_reconnect = max_reconnect
        self.base_epoch_ms = base_epoch_ms

    @property
    def is_rtsp(self) -> bool:
        return self.source_type == "rtsp"

    @property
    def is_file(self) -> bool:
        return self.source_type == "file"

    def frames(self) -> Iterator[FramePacket]:
        if self.is_rtsp:
            yield from self._rtsp_frames()
        else:
            yield from self._file_frames()

    # ------------------------------------------------------------------
    # 文件源
    # ------------------------------------------------------------------
    def _file_frames(self) -> Iterator[FramePacket]:
        import cv2

        path = Path(self.source)
        capture = _open_file_capture(path)
        try:
            video_fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
            if not (1.0 <= video_fps <= 240.0):
                logger.warning("无法读取有效帧率（%s），按 25 FPS 处理: %s", video_fps, path)
                video_fps = 25.0
            step = max(1, int(round(video_fps / self.infer_fps)))
            effective_fps = video_fps / step
            logger.info(
                "打开视频文件 %s | 源 %.2f FPS，每 %d 帧抽 1 帧，有效 %.2f FPS",
                path.name,
                video_fps,
                step,
                effective_fps,
            )

            base_ms = self.base_epoch_ms if self.base_epoch_ms is not None else int(time.time() * 1000)
            wall_start = time.monotonic()
            frame_index = 0
            emitted = 0
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                if frame_index % step == 0:
                    position_s = frame_index / video_fps
                    ts_ms = base_ms + int(round(position_s * 1000))
                    if self.realtime:
                        target = wall_start + position_s
                        delay = target - time.monotonic()
                        if delay > 0:
                            time.sleep(min(delay, 1.0))
                    yield FramePacket(
                        frame=frame,
                        ts_ms=ts_ms,
                        frame_index=frame_index,
                        position_s=position_s,
                    )
                    emitted += 1
                frame_index += 1
            logger.info("视频文件读取结束: %s，共 %d 帧，产出 %d 帧", path.name, frame_index, emitted)
        finally:
            capture.release()

    # ------------------------------------------------------------------
    # RTSP 源
    # ------------------------------------------------------------------
    def _rtsp_frames(self) -> Iterator[FramePacket]:
        attempt = 0
        frame_index = 0
        wall_start = time.monotonic()
        interval = 1.0 / self.infer_fps

        while True:
            capture = _open_rtsp_capture(self.source, self.rtsp_transport)
            if not capture.isOpened():
                capture.release()
                attempt += 1
                if not self.reconnect or (self.max_reconnect is not None and attempt > self.max_reconnect):
                    raise SourceError(f"无法打开 RTSP 流: {self._mask_url()}")
                wait = min(10.0, float(2 ** min(attempt - 1, 4)))
                logger.warning("RTSP 连接失败（第 %d 次），%.0fs 后重试: %s", attempt, wait, self._mask_url())
                time.sleep(wait)
                continue

            attempt = 0
            logger.info("RTSP 已连接: %s", self._mask_url())
            last_emit = 0.0
            try:
                while True:
                    ok, frame = capture.read()
                    if not ok or frame is None:
                        logger.warning("RTSP 读流中断，准备重连: %s", self._mask_url())
                        break
                    now = time.monotonic()
                    if now - last_emit < interval:
                        continue  # 丢弃多余帧，只保留最新
                    last_emit = now
                    yield FramePacket(
                        frame=frame,
                        ts_ms=int(time.time() * 1000),
                        frame_index=frame_index,
                        position_s=now - wall_start,
                    )
                    frame_index += 1
            finally:
                capture.release()

            if not self.reconnect or (self.max_reconnect is not None and attempt >= self.max_reconnect):
                logger.info("RTSP 源结束（不重连）: %s", self._mask_url())
                return
            attempt += 1
            wait = min(10.0, float(2 ** min(attempt - 1, 4)))
            logger.info("RTSP 将在 %.0fs 后重连（第 %d 次）", wait, attempt)
            time.sleep(wait)

    def _mask_url(self) -> str:
        """日志中隐藏 RTSP 密码。"""
        url = self.source
        if "@" in url and "://" in url:
            scheme, rest = url.split("://", 1)
            return f"{scheme}://***@{rest.split('@', 1)[1]}"
        return url
