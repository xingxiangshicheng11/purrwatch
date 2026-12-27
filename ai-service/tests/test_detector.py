"""Detector 扩展示意性单元测试：保留旧默认值，同时支持单类别 YOLO26n 配置。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.detector import COCO_CAT_CLASS_ID, Detection, Detector


def test_detector_legacy_defaults_are_unchanged() -> None:
    detector = Detector()
    assert detector.weights == "weights/yolo11n.pt"
    assert detector.classes == [COCO_CAT_CLASS_ID] == [15]
    assert detector.tracker == "bytetrack.yaml"
    legacy = Detection(bbox=(0.0, 0.0, 10.0, 10.0), confidence=0.5)
    assert legacy.track_id is None
    assert legacy.cat_id is None
    assert legacy.class_id is None
    assert legacy.class_name is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("cpu", "cpu"), ("cuda", 0), ("cuda:0", 0), ("cuda:1", 1), (0, 0), (1, 1)],
)
def test_detector_device_normalization(raw: str | int, expected: str | int) -> None:
    detector = Detector(device=raw)
    assert detector.device == expected


def test_missing_local_weights_raises_clear_error(tmp_path: Path) -> None:
    detector = Detector(weights=tmp_path / "missing.pt", classes=(0,))
    with pytest.raises(FileNotFoundError, match="模型权重文件不存在"):
        detector.load()


def test_single_class_yolo26n_configuration_is_accepted(tmp_path: Path) -> None:
    weights = tmp_path / "best.pt"
    weights.write_bytes(b"placeholder")
    detector = Detector(weights=weights, device="cpu", classes=(0,), conf=0.25, iou=0.7, imgsz=640)
    assert detector.weights == str(weights)
    assert detector.classes == [0]
    assert detector.device == "cpu"
    assert detector.conf == 0.25
    assert detector.iou == 0.7
    assert detector.imgsz == 640
