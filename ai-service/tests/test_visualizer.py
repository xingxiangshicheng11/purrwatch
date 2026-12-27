"""跟踪可视化单元测试：绘制内容、线宽、显示/退出资源释放与输出视频可读。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from app.tracker import TrackedObject
from app.video_reader import VideoReader
from app.visualizer import TrackingVisualizer


def _object(track_id: int | None = 7, bbox: tuple[float, float, float, float] = (20, 20, 100, 100)) -> TrackedObject:
    return TrackedObject(bbox=bbox, confidence=0.88, class_id=0, class_name="cat", track_id=track_id)


def test_draw_renders_boxes_labels_frame_and_fps_without_mutating_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    texts: list[str] = []
    thicknesses: list[int] = []
    real_rectangle = cv2.rectangle
    real_put_text = cv2.putText

    def capture_rectangle(
        img: Any, pt1: Any, pt2: Any, color: Any, thickness: Any = 1, *args: Any, **kwargs: Any
    ) -> Any:
        if thickness != -1:
            thicknesses.append(int(thickness))
        return real_rectangle(img, pt1, pt2, color, thickness, *args, **kwargs)

    def capture_put_text(img: Any, text: str, *args: Any, **kwargs: Any) -> Any:
        texts.append(text)
        return real_put_text(img, text, *args, **kwargs)

    monkeypatch.setattr(cv2, "rectangle", capture_rectangle)
    monkeypatch.setattr(cv2, "putText", capture_put_text)

    visualizer = TrackingVisualizer(
        fps=25.0,
        frame_size=(160, 120),
        show=False,
        save=False,
        line_width=5,
        show_fps=True,
        show_frame_index=True,
    )
    try:
        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        annotated = visualizer.draw(
            frame,
            [_object(7), _object(None, (50, 50, 120, 110))],
            frame_index=12,
            fps=23.46,
        )
        assert annotated.shape == frame.shape
        assert np.array_equal(frame, np.zeros((120, 160, 3), dtype=np.uint8))  # 输入帧未被修改
        assert not np.array_equal(annotated, frame)
        assert any("ID:7 cat 0.88" in text for text in texts)
        assert any("ID:- cat 0.88" in text for text in texts)
        assert any("Frame: 12" in text for text in texts)
        assert any("FPS: 23.5" in text for text in texts)
        assert 5 in thicknesses
    finally:
        visualizer.close()


def test_draw_can_hide_fps_and_frame_index(monkeypatch: pytest.MonkeyPatch) -> None:
    texts: list[str] = []
    real_put_text = cv2.putText

    def capture_put_text(img: Any, text: str, *args: Any, **kwargs: Any) -> Any:
        texts.append(text)
        return real_put_text(img, text, *args, **kwargs)

    monkeypatch.setattr(cv2, "putText", capture_put_text)
    visualizer = TrackingVisualizer(
        fps=10.0,
        frame_size=(160, 120),
        show_fps=False,
        show_frame_index=False,
    )
    try:
        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        visualizer.draw(frame, [_object()], frame_index=3, fps=9.0)
        assert any("ID:7 cat 0.88" in text for text in texts)
        assert not any(text.startswith("FPS:") for text in texts)
        assert not any(text.startswith("Frame:") for text in texts)
    finally:
        visualizer.close()


def test_write_output_video_is_playable(tmp_path: Path) -> None:
    output = tmp_path / "out" / "tracked.mp4"
    visualizer = TrackingVisualizer(
        fps=10.0,
        frame_size=(160, 120),
        output_path=output,
        show=False,
        save=True,
        line_width=2,
    )
    frame = np.zeros((120, 160, 3), dtype=np.uint8)
    for index in range(4):
        annotated = visualizer.draw(frame, [_object(bbox=(10 + index, 10, 100, 100))], frame_index=index + 1, fps=10.0)
        visualizer.write(annotated)
    visualizer.close()
    visualizer.close()  # 幂等

    assert output.is_file() and output.stat().st_size > 0
    assert visualizer.frames_written == 4
    with VideoReader(output) as reader:
        assert reader.width == 160
        assert reader.height == 120
        assert reader.frame_count == 4
        frames = list(reader.frames())
    assert len(frames) == 4


def test_show_window_and_wait_key_are_cleaned_up(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, Any]] = []

    monkeypatch.setattr(cv2, "namedWindow", lambda name, flag: calls.append(("namedWindow", (name, flag))))
    monkeypatch.setattr(cv2, "resizeWindow", lambda name, w, h: calls.append(("resizeWindow", (name, w, h))))
    monkeypatch.setattr(cv2, "imshow", lambda name, frame: calls.append(("imshow", (name, frame.shape))))
    monkeypatch.setattr(cv2, "waitKey", lambda delay: 0x1FF71)  # 低 8 位为 'q'
    monkeypatch.setattr(cv2, "destroyWindow", lambda name: calls.append(("destroyWindow", name)))

    visualizer = TrackingVisualizer(
        fps=10.0,
        frame_size=(2560, 1440),
        show=True,
        save=False,
        window_name="test-window",
    )
    try:
        frame = np.zeros((1440, 2560, 3), dtype=np.uint8)
        visualizer.show_frame(frame)
        assert visualizer.wait_key(1) == ord("q")
    finally:
        visualizer.close()
        visualizer.close()

    assert ("namedWindow", ("test-window", cv2.WINDOW_NORMAL)) in calls
    # 大分辨率仅缩放显示副本，窗口被限制在最大显示尺寸内
    assert ("resizeWindow", ("test-window", 1280, 720)) in calls
    assert ("imshow", ("test-window", (720, 1280, 3))) in calls
    assert calls.count(("destroyWindow", "test-window")) == 1


def test_no_save_or_show_is_noop_and_invalid_arguments_fail(tmp_path: Path) -> None:
    visualizer = TrackingVisualizer(fps=10.0, frame_size=(64, 48))
    frame = np.zeros((48, 64, 3), dtype=np.uint8)
    visualizer.write(frame)
    visualizer.show_frame(frame)
    assert visualizer.wait_key(1) == -1
    visualizer.close()
    assert visualizer.frames_written == 0

    with pytest.raises(ValueError, match="output_path"):
        TrackingVisualizer(fps=10.0, frame_size=(64, 48), save=True)
    with pytest.raises(ValueError, match=".mp4 / .avi"):
        TrackingVisualizer(fps=10.0, frame_size=(64, 48), save=True, output_path=tmp_path / "out.mkv")
    with pytest.raises(ValueError, match="line_width"):
        TrackingVisualizer(fps=10.0, frame_size=(64, 48), line_width=0)
    with pytest.raises(ValueError, match="fps"):
        TrackingVisualizer(fps=0.0, frame_size=(64, 48))
