"""独立跟踪入口测试：配置校验、正常结束、Q 退出、P 暂停/继续、无猫帧与输出可播放。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
import yaml

from app import tracking_main
from app.tracker import TrackedObject
from app.tracking_main import (
    AI_SERVICE_DIR,
    DEFAULT_CONFIG_PATH,
    TrackingConfig,
    TrackingConfigError,
    apply_overrides,
    load_tracking_config,
    main,
    parse_tracking_config,
    run_tracking,
    validate_device,
)
from app.video_reader import VideoOpenError, VideoReader


def _write_video(path: Path, frames: int = 5, width: int = 64, height: int = 48, fps: float = 10.0) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    assert writer.isOpened()
    try:
        for index in range(frames):
            writer.write(np.full((height, width, 3), (index * 30) % 256, dtype=np.uint8))
    finally:
        writer.release()
    return path


def _tracked(track_id: int | None = 7) -> TrackedObject:
    return TrackedObject(bbox=(10.0, 10.0, 50.0, 40.0), confidence=0.9, class_id=0, class_name="cat", track_id=track_id)


class _FakeTracker:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.loaded = False
        self.calls = 0
        _FakeTracker.instances.append(self)

    instances: list[_FakeTracker] = []

    def load(self) -> _FakeTracker:
        self.loaded = True
        return self

    def track(self, frame: Any) -> list[TrackedObject]:
        self.calls += 1
        if self.calls == 2:
            return []  # 模拟没有猫的帧
        if self.calls == 4:
            return [_tracked(9)]
        return [_tracked(7)]


@pytest.fixture
def fake_tracker(monkeypatch: pytest.MonkeyPatch) -> type[_FakeTracker]:
    _FakeTracker.instances = []
    monkeypatch.setattr(tracking_main, "ByteTrackTracker", _FakeTracker)
    return _FakeTracker


def _make_config(
    tmp_path: Path,
    video: Path,
    *,
    show: bool = False,
    save: bool = False,
    output: Path | None = None,
    device: int | str = "cpu",
) -> TrackingConfig:
    return TrackingConfig(
        model_path=tmp_path / "best.pt",
        device=device,
        classes=(0,),
        conf=0.25,
        iou=0.7,
        imgsz=640,
        source_video=video,
        output_video=output,
        tracker="bytetrack.yaml",
        show=show,
        save=save,
        line_width=2,
        show_fps=True,
        show_frame_index=True,
    )


def _valid_raw(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "model_path": str(tmp_path / "best.pt"),
        "device": "cpu",
        "classes": [0],
        "conf": 0.25,
        "iou": 0.7,
        "imgsz": 640,
        "source_video": str(tmp_path / "in.mp4"),
        "output_video": str(tmp_path / "out.mp4"),
        "tracker": "bytetrack.yaml",
        "show": False,
        "save": True,
        "line_width": 2,
        "show_fps": True,
        "show_frame_index": True,
    }
    raw.update(overrides)
    return raw


def test_actual_tracking_yaml_has_required_values() -> None:
    cfg = load_tracking_config(DEFAULT_CONFIG_PATH)
    assert cfg.model_path == Path(r"E:\English file\pet visual model\runs\cat_detection\yolo26n_coco\weights\best.pt")
    assert cfg.device == 0
    assert cfg.classes == (0,)
    assert cfg.conf == 0.35
    assert cfg.iou == 0.7
    assert cfg.imgsz == 640
    assert cfg.source_video == Path(
        r"E:\English file\pet visual model\_ai_work_backup\ai-service\assets\videos\Black and white cat.mp4"
    )
    assert cfg.output_video == (AI_SERVICE_DIR / "outputs" / "tracking" / "black_and_white_cat_tracked.mp4").resolve()
    assert cfg.tracker == "bytetrack.yaml"
    assert (cfg.show, cfg.save, cfg.line_width, cfg.show_fps, cfg.show_frame_index) == (True, True, 2, True, True)


def test_relative_config_paths_resolve_against_base_dir(tmp_path: Path) -> None:
    raw = _valid_raw(
        tmp_path,
        model_path="weights/best.pt",
        source_video="assets/in.mp4",
        output_video="outputs/out.mp4",
    )
    cfg = parse_tracking_config(raw, base_dir=tmp_path)
    assert cfg.model_path == tmp_path / "weights" / "best.pt"
    assert cfg.source_video == tmp_path / "assets" / "in.mp4"
    assert cfg.output_video == tmp_path / "outputs" / "out.mp4"


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"conf": 0.0}, "conf"),
        ({"iou": 1.5}, "iou"),
        ({"classes": []}, "classes"),
        ({"classes": [0, "cat"]}, "classes"),
        ({"imgsz": 16}, "imgsz"),
        ({"line_width": 0}, "line_width"),
        ({"show": "yes"}, "show"),
        ({"device": "gpu"}, "device"),
        ({"output_video": None}, "output_video"),
        ({"unexpected": 1}, "未知字段"),
    ],
)
def test_invalid_config_values_raise_clear_error(tmp_path: Path, override: dict[str, Any], message: str) -> None:
    with pytest.raises(TrackingConfigError, match=message):
        parse_tracking_config(_valid_raw(tmp_path, **override), base_dir=tmp_path)


def test_missing_config_key_raises(tmp_path: Path) -> None:
    raw = _valid_raw(tmp_path)
    raw.pop("tracker")
    with pytest.raises(TrackingConfigError, match="缺少字段"):
        parse_tracking_config(raw, base_dir=tmp_path)
    with pytest.raises(TrackingConfigError, match="配置文件不存在"):
        load_tracking_config(tmp_path / "missing.yaml")


def test_load_tracking_config_from_yaml_file(tmp_path: Path) -> None:
    path = tmp_path / "tracking.yaml"
    path.write_text(yaml.safe_dump(_valid_raw(tmp_path), allow_unicode=True), encoding="utf-8")
    cfg = load_tracking_config(path, base_dir=tmp_path)
    assert cfg.save is True
    assert cfg.output_video == tmp_path / "out.mp4"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("cpu", "cpu"), ("cuda", "cuda"), ("cuda:1", "cuda:1"), (0, 0), ("0", "0")],
)
def test_validate_device_accepts_gpu_and_cpu(raw: Any, expected: int | str) -> None:
    parsed = int(raw) if isinstance(raw, str) and raw.isdigit() else raw
    assert validate_device(parsed) == (0 if expected == "0" else expected)


def test_override_can_disable_show_and_save() -> None:
    cfg = load_tracking_config(DEFAULT_CONFIG_PATH)
    updated = apply_overrides(cfg, show=False, save=False, device="cpu", source_video="assets/override.mp4")
    assert updated.show is False
    assert updated.save is False
    assert updated.device == "cpu"
    assert updated.source_video == (AI_SERVICE_DIR / "assets" / "override.mp4").resolve()


def test_video_end_auto_exit_tracks_ids_and_output_is_playable(
    tmp_path: Path, fake_tracker: type[_FakeTracker]
) -> None:
    video = _write_video(tmp_path / "five.mp4", frames=5)
    output = tmp_path / "out" / "tracked.mp4"
    cfg = _make_config(tmp_path, video, save=True, output=output)
    summary = run_tracking(cfg)

    assert summary.frames_processed == 5
    assert summary.frames_written == 5
    assert summary.total_detections == 4  # 第 2 帧模拟无检测
    assert summary.untracked_detections == 0
    assert summary.unique_track_ids == [7, 9]
    assert summary.track_id_frame_counts == {7: 3, 9: 1}
    assert summary.stopped_by_user is False
    assert summary.average_fps > 0

    assert len(fake_tracker.instances) == 1
    assert fake_tracker.instances[0].loaded is True
    assert fake_tracker.instances[0].calls == 5
    assert fake_tracker.instances[0].kwargs["classes"] == (0,)
    assert fake_tracker.instances[0].kwargs["tracker"] == "bytetrack.yaml"

    assert output.is_file() and output.stat().st_size > 0
    with VideoReader(output) as reader:
        assert reader.frame_count == 5
        assert len(list(reader.frames())) == 5


def test_q_key_quits_early_and_releases_window(
    tmp_path: Path, fake_tracker: type[_FakeTracker], monkeypatch: pytest.MonkeyPatch
) -> None:
    video = _write_video(tmp_path / "five.mp4", frames=5)
    gui_calls: list[tuple[str, Any]] = []
    keys = iter([ord("q")])
    monkeypatch.setattr(cv2, "namedWindow", lambda *a: gui_calls.append(("namedWindow", a)))
    monkeypatch.setattr(cv2, "resizeWindow", lambda *a: gui_calls.append(("resizeWindow", a)))
    monkeypatch.setattr(cv2, "imshow", lambda *a: gui_calls.append(("imshow", a)))
    monkeypatch.setattr(cv2, "waitKey", lambda delay: next(keys, -1))
    monkeypatch.setattr(cv2, "destroyWindow", lambda *a: gui_calls.append(("destroyWindow", a)))

    cfg = _make_config(tmp_path, video, show=True, save=False)
    summary = run_tracking(cfg)
    assert summary.frames_processed == 1
    assert summary.stopped_by_user is True
    assert fake_tracker.instances[0].calls == 1
    assert any(call[0] == "imshow" for call in gui_calls)
    assert gui_calls.count(("destroyWindow", ("PurrWatch - YOLO26n + ByteTrack",))) == 1


def test_p_key_pauses_then_resumes_and_q_quits(
    tmp_path: Path, fake_tracker: type[_FakeTracker], monkeypatch: pytest.MonkeyPatch
) -> None:
    video = _write_video(tmp_path / "five.mp4", frames=5)
    delays: list[int] = []
    keys = iter([ord("p"), ord("p"), ord("q")])
    monkeypatch.setattr(cv2, "namedWindow", lambda *a: None)
    monkeypatch.setattr(cv2, "resizeWindow", lambda *a: None)
    monkeypatch.setattr(cv2, "imshow", lambda *a: None)
    monkeypatch.setattr(cv2, "destroyWindow", lambda *a: None)

    def fake_wait_key(delay: int) -> int:
        delays.append(delay)
        return next(keys, -1)

    monkeypatch.setattr(cv2, "waitKey", fake_wait_key)
    cfg = _make_config(tmp_path, video, show=True, save=False)
    summary = run_tracking(cfg)

    assert summary.frames_processed == 2
    assert summary.stopped_by_user is True
    assert delays[:3] == [1, 30, 1]  # 第 1 帧按 P 暂停、暂停循环按 P 继续、第 2 帧按 Q 退出


def test_q_while_paused_quits_without_advancing(
    tmp_path: Path, fake_tracker: type[_FakeTracker], monkeypatch: pytest.MonkeyPatch
) -> None:
    video = _write_video(tmp_path / "five.mp4", frames=5)
    keys = iter([ord("p"), ord("q")])
    monkeypatch.setattr(cv2, "namedWindow", lambda *a: None)
    monkeypatch.setattr(cv2, "resizeWindow", lambda *a: None)
    monkeypatch.setattr(cv2, "imshow", lambda *a: None)
    monkeypatch.setattr(cv2, "destroyWindow", lambda *a: None)
    monkeypatch.setattr(cv2, "waitKey", lambda delay: next(keys, -1))

    cfg = _make_config(tmp_path, video, show=True, save=False)
    summary = run_tracking(cfg)
    assert summary.frames_processed == 1
    assert summary.stopped_by_user is True
    assert fake_tracker.instances[0].calls == 1


def test_max_frames_limits_processing(tmp_path: Path, fake_tracker: type[_FakeTracker]) -> None:
    video = _write_video(tmp_path / "five.mp4", frames=5)
    cfg = _make_config(tmp_path, video)
    summary = run_tracking(cfg, max_frames=2)
    assert summary.frames_processed == 2
    assert fake_tracker.instances[0].calls == 2
    with pytest.raises(ValueError, match="max_frames"):
        run_tracking(cfg, max_frames=0)


def test_missing_video_raises_clear_error(tmp_path: Path, fake_tracker: type[_FakeTracker]) -> None:
    cfg = _make_config(tmp_path, tmp_path / "missing.mp4")
    with pytest.raises(VideoOpenError, match="不存在"):
        run_tracking(cfg)


def test_missing_model_weights_fails_before_opening_video(tmp_path: Path) -> None:
    video = _write_video(tmp_path / "three.mp4", frames=3)
    cfg = _make_config(tmp_path, video)  # model_path 指向不存在的 tmp_path/best.pt
    with pytest.raises(FileNotFoundError, match="模型权重文件不存在"):
        run_tracking(cfg)


def test_main_returns_zero_and_prints_summary(
    tmp_path: Path,
    fake_tracker: type[_FakeTracker],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    video = _write_video(tmp_path / "three.mp4", frames=3)
    output = tmp_path / "cli_out.mp4"
    config_path = tmp_path / "tracking.yaml"
    config_path.write_text(
        yaml.safe_dump(
            _valid_raw(tmp_path, source_video=str(video), output_video=str(output), save=True, show=False),
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    exit_code = main(["--config", str(config_path)])
    captured = capsys.readouterr()
    assert exit_code == 0
    payload = __import__("json").loads(captured.out)
    assert payload["frames_processed"] == 3
    assert payload["frames_written"] == 3
    assert payload["stopped_by_user"] is False
    assert output.is_file()


def test_main_returns_nonzero_on_missing_source(
    tmp_path: Path, fake_tracker: type[_FakeTracker], capsys: pytest.CaptureFixture[str]
) -> None:
    config_path = tmp_path / "tracking.yaml"
    config_path.write_text(
        yaml.safe_dump(_valid_raw(tmp_path, source_video=str(tmp_path / "nope.mp4")), allow_unicode=True),
        encoding="utf-8",
    )
    assert main(["--config", str(config_path)]) == 2
    assert "错误" in capsys.readouterr().err
