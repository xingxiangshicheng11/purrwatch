"""独立跟踪入口 ROI 集成测试：配置校验、时间戳、ZoneTracker 事件与可视化。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from app import tracking_main
from app.tracker import TrackedObject
from app.tracking_main import (
    DEFAULT_CONFIG_PATH,
    TrackingConfigError,
    frame_timestamp_ms,
    load_tracking_config,
    parse_roi_config,
    parse_tracking_config,
    run_tracking,
    tracked_objects_to_observations,
)
from app.visualizer import TrackingVisualizer

FULL_FRAME_ROI = {
    "enabled": True,
    "zones": {"food": [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]},
    "zone_rules": {
        "anchor": "bottom_center",
        "enter_confirm_s": 0.2,
        "leave_grace_s": 0.3,
        "track_lost_s": 3.0,
        "emit_leave_on_lost": True,
    },
}


def _write_video(path: Path, frames: int = 5, width: int = 64, height: int = 48, fps: float = 10.0) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    assert writer.isOpened()
    try:
        for index in range(frames):
            writer.write(np.full((height, width, 3), (index * 25) % 256, dtype=np.uint8))
    finally:
        writer.release()
    return path


def _tracked(
    track_id: int | None = 7, bbox: tuple[float, float, float, float] = (10.0, 10.0, 50.0, 40.0)
) -> TrackedObject:
    return TrackedObject(bbox=bbox, confidence=0.9, class_id=0, class_name="cat", track_id=track_id)


def _valid_raw(tmp_path: Path, **overrides: Any) -> dict[str, Any]:
    raw: dict[str, Any] = {
        "model_path": str(tmp_path / "best.pt"),
        "device": "cpu",
        "classes": [0],
        "conf": 0.35,
        "iou": 0.7,
        "imgsz": 640,
        "source_video": str(tmp_path / "in.mp4"),
        "output_video": str(tmp_path / "out.mp4"),
        "tracker": "bytetrack.yaml",
        "show": False,
        "save": False,
        "line_width": 2,
        "show_fps": True,
        "show_frame_index": True,
    }
    raw.update(overrides)
    return raw


def _config_with_roi(tmp_path: Path, video: Path, roi_raw: dict[str, Any] | None, *, save: bool = False) -> Any:
    raw = _valid_raw(
        tmp_path,
        source_video=str(video),
        output_video=str(tmp_path / "out.mp4"),
        save=save,
        show=False,
    )
    if roi_raw is not None:
        raw["roi"] = roi_raw
    return parse_tracking_config(raw, base_dir=tmp_path)


class _ScriptedTracker:
    """按帧返回预设 TrackedObject 列表的假跟踪器，不加载模型/GPU。"""

    instances: list[_ScriptedTracker] = []
    script: list[list[TrackedObject]] = []

    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.calls = 0
        self.loaded = False
        _ScriptedTracker.instances.append(self)

    def load(self) -> _ScriptedTracker:
        self.loaded = True
        return self

    def track(self, frame: Any) -> list[TrackedObject]:
        index = self.calls
        self.calls += 1
        return list(self.script[index]) if index < len(self.script) else []


def _run_script(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    script: list[list[TrackedObject]],
    roi_raw: dict[str, Any] | None,
    *,
    frames: int | None = None,
    save: bool = False,
    caplog: pytest.LogCaptureFixture | None = None,
) -> Any:
    video = _write_video(tmp_path / "video.mp4", frames=frames or max(len(script), 1))
    _ScriptedTracker.instances = []
    _ScriptedTracker.script = script
    monkeypatch.setattr(tracking_main, "ByteTrackTracker", _ScriptedTracker)
    if caplog is not None:
        caplog.set_level(logging.INFO, logger="app.tracking_main")
    cfg = _config_with_roi(tmp_path, video, roi_raw, save=save)
    return run_tracking(cfg)


def _roi_with_rules(**rules: Any) -> dict[str, Any]:
    roi = {"enabled": True, "zones": dict(FULL_FRAME_ROI["zones"]), "zone_rules": dict(FULL_FRAME_ROI["zone_rules"])}
    roi["zone_rules"].update(rules)
    return roi


# ---------------------------------------------------------------------------
# 1/2/3. 配置解析、缺省行为和非法配置
# ---------------------------------------------------------------------------
def test_roi_config_parses_multiple_zones_metadata_and_rules(tmp_path: Path) -> None:
    roi = {
        "enabled": True,
        "show_zones": True,
        "zones": {
            "food": [[0.10, 0.55], [0.40, 0.55], [0.42, 0.95], [0.08, 0.95]],
            "water": [[0.55, 0.55], [0.85, 0.55], [0.88, 0.95], [0.52, 0.95]],
            "forbidden": [[0.70, 0.05], [0.98, 0.05], [0.98, 0.40], [0.70, 0.40]],
        },
        "labels": {"food": "食盆区", "water": "水盆区", "forbidden": "禁入区"},
        "colors": {"food": [60, 200, 60], "water": [230, 150, 40], "forbidden": [50, 50, 230]},
        "zone_rules": {
            "anchor": "center",
            "enter_confirm_s": 0.5,
            "leave_grace_s": 1.5,
            "track_lost_s": 4.0,
            "emit_leave_on_lost": False,
        },
    }
    cfg = parse_tracking_config(_valid_raw(tmp_path, roi=roi), base_dir=tmp_path)
    assert cfg.roi.enabled is True
    assert cfg.roi.show_zones is True
    assert set(cfg.roi.zones) == {"food", "water", "forbidden"}
    assert cfg.roi.zones["food"][0] == (0.10, 0.55)
    assert len(cfg.roi.zones["forbidden"]) == 4
    assert cfg.roi.labels == {"food": "食盆区", "water": "水盆区", "forbidden": "禁入区"}
    assert cfg.roi.colors["food"] == (60, 200, 60)
    assert cfg.roi.zone_rules.anchor == "center"
    assert cfg.roi.zone_rules.enter_confirm_s == 0.5
    assert cfg.roi.zone_rules.leave_grace_s == 1.5
    assert cfg.roi.zone_rules.track_lost_s == 4.0
    assert cfg.roi.zone_rules.emit_leave_on_lost is False


def test_roi_omitted_defaults_disabled_and_actual_tracking_yaml_remains_compatible() -> None:
    cfg = load_tracking_config(DEFAULT_CONFIG_PATH)
    assert cfg.conf == 0.35
    assert cfg.roi.enabled is False
    assert cfg.roi.zones == {}
    assert cfg.roi.zone_rules.anchor == "bottom_center"
    # 未配置 roi 时不要求 zones，旧行为保持
    assert parse_roi_config(None).enabled is False
    assert parse_roi_config({"enabled": False}).enabled is False


@pytest.mark.parametrize(
    ("roi", "message"),
    [
        ({"enabled": True, "zones": {}}, "roi.zones"),
        ({"enabled": True, "zones": {"kitchen": [[0, 0], [1, 0], [1, 1]]}}, "区域名"),
        ({"enabled": True, "zones": {"food": [[0, 0], [1, 0]]}}, "至少需要 3 个顶点"),
        ({"enabled": True, "zones": {"food": [[0, 0], [1.2, 0], [1, 1]]}}, "0~1"),
        ({"enabled": True, "zones": {"food": [[0, 0], ["x", 0], [1, 1]]}}, "数字"),
        ({"enabled": True, "zones": {"food": [[0, 0], [True, 0], [1, 1]]}}, "数字"),
        ({"enabled": True, "zones": {"food": [[0, 0], [1, 0], [1, float("nan")]]}}, "数字"),
        ({"enabled": True, "zones": {"food": [[0, 0], [0, 0], [0, 0]]}}, "面积过小"),
        ({"enabled": True, "zones": {"food": [[0, 0], [0.5, 0.5], [1, 1]]}}, "面积过小"),
        ({"enabled": True, "zones": "not-a-dict"}, "roi.zones"),
        ({"enabled": "yes", "zones": FULL_FRAME_ROI["zones"]}, "roi.enabled"),
        ({"enabled": True, "zones": FULL_FRAME_ROI["zones"], "zone_rules": {"anchor": "top"}}, "anchor"),
        ({"enabled": True, "zones": FULL_FRAME_ROI["zones"], "zone_rules": {"enter_confirm_s": -1}}, "enter_confirm_s"),
        (
            {"enabled": True, "zones": FULL_FRAME_ROI["zones"], "zone_rules": {"emit_leave_on_lost": "yes"}},
            "emit_leave_on_lost",
        ),
        ({"enabled": True, "zones": FULL_FRAME_ROI["zones"], "labels": {"kitchen": "x"}}, "未定义"),
        ({"enabled": True, "zones": FULL_FRAME_ROI["zones"], "colors": {"food": [300, 0, 0]}}, "BGR"),
        ({"enabled": True, "zones": FULL_FRAME_ROI["zones"], "unknown": 1}, "未知字段"),
    ],
)
def test_invalid_roi_config_is_rejected(tmp_path: Path, roi: dict[str, Any], message: str) -> None:
    with pytest.raises(TrackingConfigError, match=message):
        parse_tracking_config(_valid_raw(tmp_path, roi=roi), base_dir=tmp_path)


def test_roi_not_mapping_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(TrackingConfigError, match="roi 应为映射"):
        parse_tracking_config(_valid_raw(tmp_path, roi=["food"]), base_dir=tmp_path)


# ---------------------------------------------------------------------------
# 4/5. TrackedObject -> Observation 与视频时间戳
# ---------------------------------------------------------------------------
def test_tracked_objects_to_observations_converts_and_ignores_none() -> None:
    objects = [
        _tracked(7, (10.0, 20.0, 30.0, 40.0)),
        _tracked(None),  # 必须忽略
        _tracked(9, (1.5, 2.5, 3.5, 4.5)),
    ]
    observations = tracked_objects_to_observations(objects)
    assert [obs.track_id for obs in observations] == [7, 9]
    first = observations[0]
    assert first.bbox == (10.0, 20.0, 30.0, 40.0)
    assert first.confidence == 0.9
    assert observations[1].bbox == (1.5, 2.5, 3.5, 4.5)
    assert tracked_objects_to_observations([]) == []
    assert tracked_objects_to_observations([_tracked(None)]) == []


def test_frame_timestamp_ms_is_based_on_video_frame_and_fps() -> None:
    assert frame_timestamp_ms(1, 30.0) == 0
    assert frame_timestamp_ms(2, 10.0) == 100
    assert frame_timestamp_ms(31, 30.0) == 1000
    assert frame_timestamp_ms(300, 29.97) == round(299 * 1000.0 / 29.97)
    # 使用视频时间：与处理耗时/系统墙钟无关
    assert frame_timestamp_ms(101, 50.0) == 2000
    for bad_frame, bad_fps in [
        (0, 10.0),
        (-1, 10.0),
        (1.5, 10.0),
        (True, 10.0),
        (1, 0.0),
        (1, -10.0),
        (1, float("nan")),
    ]:
        with pytest.raises(TrackingConfigError):
            frame_timestamp_ms(bad_frame, bad_fps)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# 6-10. ZoneTracker 集成：enter_confirm / leave_grace / track_lost / flush / shared
# ---------------------------------------------------------------------------
def test_roi_disabled_keeps_old_tracking_behavior(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    summary = _run_script(tmp_path, monkeypatch, [[_tracked(7)]] * 4, roi_raw=None, frames=4)
    assert summary.frames_processed == 4
    assert summary.zone_events == []
    assert "zone_events" not in summary.as_dict()
    assert "cat 0.9" not in str(summary.as_dict())


def test_roi_enter_confirm_is_respected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # 10 FPS，enter_confirm_s=0.2 -> 第 3 帧 ts=200ms 才确认 enter
    summary = _run_script(
        tmp_path,
        monkeypatch,
        [[_tracked(7)]] * 5,
        roi_raw=_roi_with_rules(enter_confirm_s=0.2, leave_grace_s=1.0),
        frames=5,
    )
    enters = [event for event in summary.zone_events if event["state"] == "enter"]
    assert len(enters) == 1
    assert enters[0]["zone"] == "food"
    assert enters[0]["track_id"] == 7
    assert enters[0]["ts_ms"] == 200


def test_roi_leave_grace_does_not_leave_on_short_gap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # 10 FPS，进入后短暂缺失 2 帧（200ms）又恢复；leave_grace_s=0.3 -> 不误触发 LEAVE
    script: list[list[TrackedObject]] = [
        [_tracked(7)],  # frame 1 ts=0 enter
        [_tracked(7)],  # frame 2 ts=100
        [],  # frame 3 ts=200 short gap
        [],  # frame 4 ts=300 short gap
        [_tracked(7)],  # frame 5 ts=400 恢复，未超过宽限
        [],  # frame 6 ts=500
        [],  # frame 7 ts=600
        [],  # frame 8 ts=700
        [],  # frame 9 ts=800 > 300ms -> leave
    ]
    summary = _run_script(
        tmp_path,
        monkeypatch,
        script,
        roi_raw=_roi_with_rules(enter_confirm_s=0.0, leave_grace_s=0.3, track_lost_s=3.0),
        frames=9,
        caplog=caplog,
    )
    enters = [event for event in summary.zone_events if event["state"] == "enter"]
    leaves = [event for event in summary.zone_events if event["state"] == "leave"]
    assert len(enters) == 1 and enters[0]["ts_ms"] == 0
    assert len(leaves) == 1, f"短暂遮挡不应产生 LEAVE: {summary.zone_events}"
    assert leaves[0]["ts_ms"] == 800  # 第 9 帧才超过 leave_grace_s
    assert "reason=lost" in caplog.text


def test_roi_track_lost_s_triggers_lost_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # leave_grace_s=1.0 但 track_lost_s=0.2：第 4 帧 ts=300 > 200ms 触发 lost leave
    script: list[list[TrackedObject]] = [
        [_tracked(7)],
        [],
        [],
        [],
        [],
    ]
    summary = _run_script(
        tmp_path,
        monkeypatch,
        script,
        roi_raw=_roi_with_rules(enter_confirm_s=0.0, leave_grace_s=1.0, track_lost_s=0.2),
        frames=5,
        caplog=caplog,
    )
    leaves = [event for event in summary.zone_events if event["state"] == "leave"]
    assert len(leaves) == 1
    assert leaves[0]["ts_ms"] == 300
    assert "reason=lost" in caplog.text
    assert "track_id=7" in caplog.text


def test_roi_flush_emits_leave_at_video_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # 10 FPS 5 帧，猫始终在 ROI 内；EOS 时 flush 生成 leave（最后一帧 ts=400）
    summary = _run_script(
        tmp_path,
        monkeypatch,
        [[_tracked(7)]] * 5,
        roi_raw=_roi_with_rules(enter_confirm_s=0.0, leave_grace_s=1.2),
        frames=5,
        caplog=caplog,
    )
    assert [(e["state"], e["ts_ms"]) for e in summary.zone_events] == [("enter", 0), ("leave", 400)]
    assert "reason=eos" in caplog.text
    assert "dwell_s=0.4" in caplog.text


def test_roi_multicat_shared_zone_is_marked_uncertain(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    script = [[_tracked(7), _tracked(9)]] * 3
    summary = _run_script(
        tmp_path,
        monkeypatch,
        script,
        roi_raw=_roi_with_rules(enter_confirm_s=0.0, leave_grace_s=1.2),
        frames=3,
        caplog=caplog,
    )
    enters = [e for e in summary.zone_events if e["state"] == "enter"]
    assert {e["track_id"] for e in enters} == {7, 9}
    assert all(e["zone"] == "food" for e in enters)
    assert all(e["cat_id"] == "unknown" and e["identity"] == "uncertain" for e in enters)
    enter_logs = [record.getMessage() for record in caplog.records if "ROI ENTER" in record.getMessage()]
    assert len(enter_logs) == 2
    assert all("shared=True" in message for message in enter_logs)


def test_roi_integration_saves_output_video(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    summary = _run_script(
        tmp_path,
        monkeypatch,
        [[_tracked(7)]] * 4,
        roi_raw=_roi_with_rules(enter_confirm_s=0.0, leave_grace_s=1.2),
        frames=4,
        save=True,
    )
    output = tmp_path / "out.mp4"
    assert summary.frames_written == 4
    assert output.is_file() and output.stat().st_size > 0
    with cv2.VideoCapture(str(output)) as cap:
        assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 4


# ---------------------------------------------------------------------------
# 11/12. ROI 可视化：位置、标签、颜色、层级与 show_zones 开关
# ---------------------------------------------------------------------------
def _capture_visual_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    calls: list[tuple[str, Any]] = []
    real_polylines = cv2.polylines
    real_rectangle = cv2.rectangle
    real_put_text = cv2.putText

    def polylines(img: Any, pts: Any, *args: Any, **kwargs: Any) -> Any:
        calls.append(("polylines", {"pts": np.asarray(pts[0]).reshape(-1, 2).tolist(), "args": args, "kwargs": kwargs}))
        return real_polylines(img, pts, *args, **kwargs)

    def rectangle(img: Any, pt1: Any, pt2: Any, *args: Any, **kwargs: Any) -> Any:
        if kwargs.get("thickness", args[2] if len(args) > 2 else 1) != -1:
            calls.append(("rectangle", (pt1, pt2)))
        return real_rectangle(img, pt1, pt2, *args, **kwargs)

    def put_text(img: Any, text: str, *args: Any, **kwargs: Any) -> Any:
        calls.append(("putText", {"text": text, "args": args, "kwargs": kwargs}))
        return real_put_text(img, text, *args, **kwargs)

    monkeypatch.setattr(cv2, "polylines", polylines)
    monkeypatch.setattr(cv2, "rectangle", rectangle)
    monkeypatch.setattr(cv2, "putText", put_text)
    return calls


def test_tracking_visualizer_draws_roi_before_boxes_with_pixel_coords(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _capture_visual_calls(monkeypatch)
    visualizer = TrackingVisualizer(
        fps=10.0,
        frame_size=(160, 120),
        line_width=3,
        zones={"food": ((0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (0.0, 0.5))},
        zone_labels={"food": "食盆区"},
        zone_colors={"food": (1, 2, 3)},
        show_zones=True,
    )
    try:
        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        annotated = visualizer.draw(frame, [_tracked(7)], frame_index=12, fps=23.46)
        assert annotated.shape == frame.shape
        assert np.array_equal(frame, np.zeros((120, 160, 3), dtype=np.uint8))
    finally:
        visualizer.close()

    poly_calls = [item for item in calls if item[0] == "polylines"]
    assert len(poly_calls) == 1
    detail = poly_calls[0][1]
    assert detail["pts"] == [[0, 0], [80, 0], [80, 60], [0, 60]]
    assert detail["kwargs"]["color"] == (1, 2, 3)
    assert detail["kwargs"]["thickness"] == 3
    assert detail["kwargs"]["isClosed"] is True

    poly_index = next(i for i, item in enumerate(calls) if item[0] == "polylines")
    rect_indices = [i for i, item in enumerate(calls) if item[0] == "rectangle"]
    assert rect_indices and poly_index < rect_indices[0]
    roi_label_index = next(i for i, item in enumerate(calls) if item[0] == "putText" and item[1]["text"] == "食盆区")
    assert poly_index < roi_label_index < rect_indices[0]

    texts = [item[1]["text"] for item in calls if item[0] == "putText"]
    assert any("ID:7 cat 0.90" in text for text in texts)
    assert any(text == "Frame: 12" for text in texts)
    assert any(text.startswith("FPS: 23.5") for text in texts)


def test_tracking_visualizer_show_zones_false_skips_roi(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _capture_visual_calls(monkeypatch)
    visualizer = TrackingVisualizer(
        fps=10.0,
        frame_size=(160, 120),
        zones={"food": ((0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (0.0, 0.5))},
        zone_labels={"food": "食盆区"},
        zone_colors={"food": (1, 2, 3)},
        show_zones=False,
    )
    try:
        frame = np.zeros((120, 160, 3), dtype=np.uint8)
        visualizer.draw(frame, [_tracked(7)], frame_index=3, fps=9.0)
    finally:
        visualizer.close()

    assert not any(item[0] == "polylines" for item in calls)
    texts = [item[1]["text"] for item in calls if item[0] == "putText"]
    assert "食盆区" not in texts
    assert any("ID:7 cat 0.90" in text for text in texts)
    assert any(text == "Frame: 3" for text in texts)


def test_tracking_visualizer_without_roi_keeps_original_draw_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _capture_visual_calls(monkeypatch)
    visualizer = TrackingVisualizer(fps=10.0, frame_size=(160, 120))
    try:
        visualizer.draw(np.zeros((120, 160, 3), dtype=np.uint8), [_tracked(7)], frame_index=1, fps=10.0)
    finally:
        visualizer.close()
    assert not any(item[0] == "polylines" for item in calls)
