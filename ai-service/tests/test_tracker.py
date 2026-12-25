"""ByteTrack 跟踪封装单元测试（使用 Fake YOLO，不依赖 GPU 或真实权重）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest
import ultralytics

from app.detector import Detector
from app.tracker import ByteTrackTracker, TrackedObject


class _FakeArray:
    def __init__(self, values: Any) -> None:
        self._values = np.asarray(values)

    def detach(self) -> _FakeArray:
        return self

    def cpu(self) -> _FakeArray:
        return self

    def numpy(self) -> np.ndarray:
        return self._values


class _FakeBoxes:
    def __init__(
        self,
        *,
        xyxy: list[list[float]] | None = None,
        conf: list[float] | None = None,
        cls: list[int] | None = None,
        ids: list[int] | None = None,
    ) -> None:
        xyxy = xyxy or []
        conf = conf or []
        cls = cls or []
        n = len(xyxy)
        boxes = np.asarray(xyxy, dtype=float).reshape(n, 4)
        self.xyxy = _FakeArray(boxes)
        self.conf = _FakeArray(np.asarray(conf, dtype=float).reshape(n))
        self.cls = _FakeArray(np.asarray(cls, dtype=int).reshape(n))
        self.id = None if ids is None else _FakeArray(np.asarray(ids, dtype=int).reshape(n))

    def __len__(self) -> int:
        return len(self.xyxy.numpy())


class _FakeResult:
    def __init__(self, boxes: _FakeBoxes) -> None:
        self.boxes = boxes


@pytest.fixture
def fake_yolo(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"instances": [], "responses": []}

    class FakeYOLO:
        def __init__(self, weights: str) -> None:
            self.weights = weights
            self.names = {0: "cat"}
            self.track_calls: list[dict[str, Any]] = []
            state["instances"].append(self)

        def track(self, frame: Any, **kwargs: Any) -> list[_FakeResult]:
            self.track_calls.append(kwargs)
            index = len(self.track_calls) - 1
            responses = state["responses"]
            if index >= len(responses):
                return [_FakeResult(_FakeBoxes())]
            return [responses[index]]

    monkeypatch.setattr(ultralytics, "YOLO", FakeYOLO)
    return state


def _weights(tmp_path: Path) -> Path:
    path = tmp_path / "best.pt"
    path.write_bytes(b"fake")
    return path


def test_tracker_reads_fields_and_reuses_same_model(fake_yolo: dict[str, Any], tmp_path: Path) -> None:
    fake_yolo["responses"] = [
        _FakeResult(_FakeBoxes(xyxy=[[10, 20, 110, 220]], conf=[0.9], cls=[0], ids=[7])),
        _FakeResult(_FakeBoxes(xyxy=[[12, 21, 112, 221]], conf=[0.8], cls=[0], ids=[7])),
        _FakeResult(_FakeBoxes()),  # 没有检测结果的帧
        _FakeResult(_FakeBoxes(xyxy=[[14, 22, 114, 222]], conf=[0.85], cls=[0], ids=[7])),
    ]
    tracker = ByteTrackTracker(
        weights=_weights(tmp_path),
        device=0,
        imgsz=640,
        conf=0.25,
        iou=0.7,
    )
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    results = [tracker.track(frame) for _ in range(4)]

    # 连续 4 帧只创建/加载 1 次 YOLO 模型
    assert len(fake_yolo["instances"]) == 1
    model = fake_yolo["instances"][0]
    assert tracker.load() is model
    assert len(fake_yolo["instances"]) == 1
    assert len(model.track_calls) == 4

    expected_kwargs = {
        "persist": True,
        "classes": [0],
        "conf": 0.25,
        "iou": 0.7,
        "imgsz": 640,
        "device": 0,
        "tracker": "bytetrack.yaml",
        "verbose": False,
    }
    for call in model.track_calls:
        for key, value in expected_kwargs.items():
            assert call[key] == value

    assert results[0] == [
        TrackedObject(
            bbox=(10.0, 20.0, 110.0, 220.0),
            confidence=pytest.approx(0.9),
            class_id=0,
            class_name="cat",
            track_id=7,
        )
    ]
    assert results[1][0].track_id == 7
    assert results[2] == []
    assert results[3][0].track_id == 7
    assert results[3][0].bbox == (14.0, 22.0, 114.0, 222.0)

    sample = results[0][0].as_dict()
    assert sample == {
        "bbox": [10.0, 20.0, 110.0, 220.0],
        "confidence": 0.9,
        "class_id": 0,
        "class_name": "cat",
        "track_id": 7,
    }


def test_tracker_filters_non_target_classes_and_preserves_missing_track_id(
    fake_yolo: dict[str, Any], tmp_path: Path
) -> None:
    fake_yolo["responses"] = [
        _FakeResult(
            _FakeBoxes(
                xyxy=[[10, 20, 110, 220], [30, 40, 130, 240]],
                conf=[0.95, 0.8],
                cls=[1, 0],
                ids=[1, 2],
            )
        ),
        _FakeResult(_FakeBoxes(xyxy=[[15, 25, 115, 225]], conf=[0.7], cls=[0], ids=None)),
        _FakeResult(_FakeBoxes()),
    ]
    tracker = ByteTrackTracker(weights=_weights(tmp_path), device="cpu")
    frame = np.zeros((64, 64, 3), dtype=np.uint8)

    first = tracker.track(frame)
    assert len(first) == 1
    assert first[0].class_id == 0
    assert first[0].class_name == "cat"
    assert first[0].track_id == 2

    second = tracker.track(frame)
    assert len(second) == 1
    assert second[0].track_id is None  # 没有 track_id 时不伪造

    assert tracker.track(frame) == []


def test_tracker_missing_weights_raises_before_creating_model(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    created: list[Any] = []

    def fail_if_called(*args: Any, **kwargs: Any) -> Any:
        created.append((args, kwargs))
        raise AssertionError("模型不应在权重缺失时创建")

    monkeypatch.setattr(ultralytics, "YOLO", fail_if_called)
    tracker = ByteTrackTracker(weights=tmp_path / "missing.pt", classes=[0])
    with pytest.raises(FileNotFoundError, match="模型权重文件不存在"):
        tracker.load()
    assert created == []


def test_tracker_can_wrap_injected_detector_without_duplicate_construction(tmp_path: Path) -> None:
    detector = Detector(weights=tmp_path / "missing.pt", classes=[0], device="cpu")
    tracker = ByteTrackTracker(detector=detector)
    assert tracker.detector is detector
    assert tracker.tracker_config == "bytetrack.yaml"
