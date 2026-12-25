"""视频逐帧读取器单元测试（使用临时目录中的合成视频，不依赖外部素材）。"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from app.video_reader import VideoOpenError, VideoReader


def _write_video(
    path: Path,
    *,
    frames: int = 5,
    width: int = 64,
    height: int = 48,
    fps: float = 10.0,
    fourcc: str = "mp4v",
) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*fourcc), fps, (width, height))
    assert writer.isOpened(), f"无法创建测试视频: {path}"
    try:
        for index in range(frames):
            frame = np.full((height, width, 3), (index * 37) % 256, dtype=np.uint8)
            writer.write(frame)
    finally:
        writer.release()
    return path


@pytest.mark.parametrize(
    ("suffix", "fourcc", "frames"),
    [
        (".mp4", "mp4v", 5),
        (".avi", "MJPG", 4),
    ],
)
def test_reads_supported_video_and_metadata(tmp_path: Path, suffix: str, fourcc: str, frames: int) -> None:
    path = _write_video(tmp_path / f"sample{suffix}", frames=frames, fourcc=fourcc)
    reader = VideoReader(path)
    assert reader.width == 64
    assert reader.height == 48
    assert reader.fps == pytest.approx(10.0, abs=0.1)
    assert reader.frame_count == frames
    assert reader.is_released is False

    collected = list(reader.frames())
    assert len(collected) == frames
    assert all(frame.shape == (48, 64, 3) for frame in collected)
    assert reader.is_released is True


def test_context_manager_reads_every_frame_and_releases(tmp_path: Path) -> None:
    path = _write_video(tmp_path / "context.mp4", frames=3)
    with VideoReader(path) as reader:
        first = reader.read()
        second = reader.read()
        assert first is not None and second is not None
        assert first.shape == (48, 64, 3)
        assert reader.is_released is False

    assert reader.is_released is True
    assert reader.read() is None
    reader.close()  # 重复释放应安全
    assert reader.is_released is True


def test_read_returns_none_after_end_of_video(tmp_path: Path) -> None:
    path = _write_video(tmp_path / "finite.avi", frames=2, fourcc="MJPG")
    with VideoReader(path) as reader:
        assert reader.read() is not None
        assert reader.read() is not None
        assert reader.read() is None
        assert reader.read() is None


def test_frames_generator_releases_when_closed_early(tmp_path: Path) -> None:
    path = _write_video(tmp_path / "early_close.mp4", frames=4)
    reader = VideoReader(path)
    generator = reader.frames()
    assert next(generator) is not None
    assert reader.is_released is False

    generator.close()
    assert reader.is_released is True


def test_missing_video_raises_clear_error(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.mp4"
    with pytest.raises(VideoOpenError, match="不存在"):
        VideoReader(missing)


def test_unsupported_extension_raises(tmp_path: Path) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("not a video", encoding="utf-8")
    with pytest.raises(VideoOpenError, match="不支持"):
        VideoReader(path)


def test_corrupt_video_raises_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "corrupt.mp4"
    path.write_bytes(b"not a valid mp4 file")
    with pytest.raises(VideoOpenError, match="无法打开|元数据"):
        VideoReader(path)
