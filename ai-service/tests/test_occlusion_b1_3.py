"""Stage B1.3 测试：AI 辅助预标注原生产物与既有转换/校验兼容性（合成图片/假 predictor，不加载真实模型）。"""

from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
import yaml

from app.detector import Detection
from app.tracking_main import DEFAULT_CONFIG_PATH, load_tracking_config
from scripts import convert_xanylabeling_annotations as convert
from scripts import extract_occlusion_frames as extract
from scripts import preannotate_occlusion_frames as pre
from scripts import validate_occlusion_annotations as validate

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]


def _write_video(path: Path, *, frames: int = 10, width: int = 80, height: int = 60, fps: float = 10.0) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    assert writer.isOpened(), f"无法创建合成测试视频: {path}"
    try:
        for index in range(frames):
            color = ((index * 23) % 256, (index * 17) % 256, (index * 31) % 256)
            writer.write(np.full((height, width, 3), color, dtype=np.uint8))
    finally:
        writer.release()
    return path


def _setup_study(tmp_path: Path, *, frames: list[int] | None = None) -> tuple[Path, Path, dict[str, Any]]:
    frames = frames or [1, 4, 7]
    video = _write_video(tmp_path / "demo cats.mp4", frames=10, width=80, height=60, fps=10.0)
    root = tmp_path / "study"
    output_dir = root / "extracted_frames" / "demo_cats"
    metadata_path = root / "metadata" / "demo_cats.json"
    metadata = extract.extract_frames(
        video,
        output_dir=output_dir,
        metadata_path=metadata_path,
        video_key="demo_cats",
        frames=frames,
    )
    return root, metadata_path, metadata


def _frame(study_root: Path, key: str, frame_index: int) -> dict[str, Any]:
    metadata = json.loads((study_root / "metadata" / f"{key}.json").read_text(encoding="utf-8"))
    return next(item for item in metadata["frames"] if item["frame_index"] == frame_index)


# ---------------------------------------------------------------------------
# selection / metadata / guards
# ---------------------------------------------------------------------------
def test_parse_selection_valid() -> None:
    assert pre.parse_selection("Multiple_cats:88, partially_blocked:55, eating:249") == [
        ("Multiple_cats", 88),
        ("partially_blocked", 55),
        ("eating", 249),
    ]


@pytest.mark.parametrize(
    "spec",
    ["", "   ", "Multiple_cats", "Multiple_cats:0", "Multiple_cats:abc", ",Multiple_cats:1", "a:1,a:1", ":1", "a:1,"],
)
def test_parse_selection_invalid(spec: str) -> None:
    with pytest.raises(pre.PreannotationError):
        pre.parse_selection(spec)


def test_load_selected_frames_metadata_and_hash(tmp_path: Path) -> None:
    study_root, metadata_path, metadata = _setup_study(tmp_path)
    frames = pre.load_selected_frames([("demo_cats", 1), ("demo_cats", 4)], study_root=study_root)
    assert [frame.video_key for frame in frames] == ["demo_cats", "demo_cats"]
    assert [frame.frame_index for frame in frames] == [1, 4]
    first = frames[0]
    assert first.filename == "demo_cats_frame_000001.png"
    assert first.video == "demo cats.mp4"
    assert first.width == 80 and first.height == 60
    assert first.timestamp_ms == 0
    assert first.source_sha256 == metadata["frames"][0]["sha256"]
    assert first.metadata_path == metadata_path
    assert pre._sha256_file(first.source_image_path) == first.source_sha256

    with pytest.raises(pre.PreannotationError, match="候选帧不存在"):
        pre.load_selected_frames([("demo_cats", 999)], study_root=study_root)
    with pytest.raises(pre.PreannotationError, match="元数据文件不存在"):
        pre.load_selected_frames([("missing_video", 1)], study_root=study_root)

    first.source_image_path.write_bytes(b"tampered")
    with pytest.raises(pre.PreannotationError, match="SHA256 与元数据不一致"):
        pre.load_selected_frames([("demo_cats", 1)], study_root=study_root)


def _locate_official_weight() -> Path | None:
    candidates: list[Path] = []
    env_weight = os.environ.get("PURRWATCH_DESKTOP_WEIGHTS")
    if env_weight:
        candidates.append(Path(env_weight))
    candidates.append(AI_SERVICE_ROOT / "weights" / "yolo26n_cat.pt")
    candidates.append(AI_SERVICE_ROOT / "weights" / "best.pt")
    for ancestor in AI_SERVICE_ROOT.parents[:4]:
        candidates.append(ancestor / "runs" / "cat_detection" / "yolo26n_coco" / "weights" / "best.pt")
        candidates.append(ancestor / "weights" / "yolo26n_cat.pt")
    for candidate in candidates:
        if candidate.is_file() and pre._sha256_file(candidate) == pre.OFFICIAL_WEIGHT_SHA256:
            return candidate
    return None


def test_verify_official_model_guards_conf_config_and_weight(tmp_path: Path) -> None:
    config = load_tracking_config(DEFAULT_CONFIG_PATH)
    official_weight = _locate_official_weight()
    if official_weight is None:
        pytest.skip("正式模型权重不在本机/未设置 PURRWATCH_DESKTOP_WEIGHTS（模型不入库）")
    # 正式配置 + 正式权重应通过（只读哈希检查，不加载模型）
    pre.verify_official_model(dataclasses.replace(config, model_path=official_weight), DEFAULT_CONFIG_PATH)

    with pytest.raises(pre.PreannotationError, match="conf=0.35"):
        pre.verify_official_model(dataclasses.replace(config, conf=0.5), DEFAULT_CONFIG_PATH)

    changed_config = tmp_path / "tracking_changed.yaml"
    changed_config.write_text(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    with pytest.raises(pre.PreannotationError, match="tracking.yaml 哈希"):
        pre.verify_official_model(config, changed_config)

    missing_weight = tmp_path / "missing.pt"
    with pytest.raises(pre.PreannotationError, match="正式权重不存在"):
        pre.verify_official_model(dataclasses.replace(config, model_path=missing_weight), DEFAULT_CONFIG_PATH)

    fake_weight = tmp_path / "fake.pt"
    fake_weight.write_bytes(b"not the official weights")
    with pytest.raises(pre.PreannotationError, match="权重 SHA256"):
        pre.verify_official_model(dataclasses.replace(config, model_path=fake_weight), DEFAULT_CONFIG_PATH)


def test_preannotation_constants_match_converter_and_configs() -> None:
    assert set(pre.LABEL_FLAG_KEYS) == convert.LABEL_FLAG_KEYS
    yaml_data = yaml.safe_load(
        (AI_SERVICE_ROOT / "configs" / "xanylabeling_b1_label_flags.yaml").read_text(encoding="utf-8")
    )
    assert list(pre.LABEL_FLAG_KEYS) == yaml_data["cat"]
    image_flags = (
        (AI_SERVICE_ROOT / "configs" / "xanylabeling_b1_image_flags.txt").read_text(encoding="utf-8").splitlines()
    )
    assert list(pre.IMAGE_FLAG_KEYS) == image_flags


# ---------------------------------------------------------------------------
# 原生预标注 JSON 结构
# ---------------------------------------------------------------------------
def test_build_native_payload_pending_defaults_and_no_identity_guess() -> None:
    payload = pre.build_native_payload(
        "frame_000001.png",
        width=80,
        height=60,
        detections=[
            Detection(bbox=(5.0, 5.0, 40.0, 30.0), confidence=0.91234567),
            Detection(bbox=(30.0, 10.0, 75.0, 55.0), confidence=0.35),
        ],
    )
    assert set(payload.keys()) == {
        "version",
        "flags",
        "checked",
        "shapes",
        "imagePath",
        "imageData",
        "imageHeight",
        "imageWidth",
        "description",
    }
    assert payload["version"] == "4.3.5"
    assert payload["imagePath"] == "frame_000001.png"
    assert payload["imageData"] is None
    assert payload["imageWidth"] == 80 and payload["imageHeight"] == 60
    assert payload["checked"] is False
    assert payload["description"] == ""
    assert payload["flags"] == {key: False for key in pre.IMAGE_FLAG_KEYS}

    assert len(payload["shapes"]) == 2
    for shape in payload["shapes"]:
        assert shape["review_status"] == "pending"
        assert shape["label"] == "cat"
        assert shape["shape_type"] == "rectangle"
        assert shape["group_id"] is None
        assert shape["description"] == ""
        assert shape["difficult"] is False
        assert shape["attributes"] == {}
        assert shape["kie_linking"] == []
        assert shape["flags"] == {key: False for key in pre.LABEL_FLAG_KEYS}
        assert len(shape["points"]) == 4
        x1, y1 = shape["points"][0]
        x2, y2 = shape["points"][2]
        assert x1 < x2 and y1 < y2
        assert 0 <= x1 and 0 <= y1 and x2 <= 80 and y2 <= 60

    assert payload["shapes"][0]["score"] == 0.912346
    assert payload["shapes"][0]["points"] == [[5.0, 5.0], [40.0, 5.0], [40.0, 30.0], [5.0, 30.0]]
    # 低分/重叠框也原样保留，不做额外去重/筛选/身份猜测
    assert payload["shapes"][1]["score"] == 0.35
    assert payload["shapes"][1]["points"] == [[30.0, 10.0], [75.0, 10.0], [75.0, 55.0], [30.0, 55.0]]


def test_build_native_payload_zero_detections_and_clipping() -> None:
    empty = pre.build_native_payload("empty.png", width=80, height=60, detections=[])
    assert empty["shapes"] == []
    assert empty["checked"] is False
    assert all(value is False for value in empty["flags"].values())

    clipped = pre.build_native_payload(
        "clip.png",
        width=80,
        height=60,
        detections=[
            Detection(bbox=(-5.0, -2.0, 90.0, 70.0), confidence=0.8),
            Detection(bbox=(5.0, 5.0, 5.0, 20.0), confidence=0.7),  # 零宽退化框 -> 不写入
        ],
    )
    assert len(clipped["shapes"]) == 1
    assert clipped["shapes"][0]["points"] == [[0.0, 0.0], [80.0, 0.0], [80.0, 60.0], [0.0, 60.0]]


# ---------------------------------------------------------------------------
# 生成与转换兼容
# ---------------------------------------------------------------------------
def test_generate_preannotations_and_convert_pending(tmp_path: Path) -> None:
    study_root, metadata_path, metadata = _setup_study(tmp_path)
    frames = pre.load_selected_frames([("demo_cats", 1), ("demo_cats", 4)], study_root=study_root)
    output_dir = tmp_path / "preannot"
    seen_shapes: list[tuple[int, ...]] = []

    def fake_predict(image: np.ndarray) -> list[Detection]:
        seen_shapes.append(tuple(image.shape))
        if len(seen_shapes) == 1:
            return [
                Detection(bbox=(5.0, 5.0, 40.0, 30.0), confidence=0.91),
                Detection(bbox=(30.0, 10.0, 75.0, 55.0), confidence=0.36),
            ]
        return []

    model_info = {"weights_sha256": "dummy", "conf": 0.35, "note": "fake predictor for unit test"}
    manifest = pre.generate_preannotations(
        frames, output_dir, fake_predict, model_info=model_info, study_root=study_root
    )
    assert seen_shapes == [(60, 80, 3), (60, 80, 3)]
    assert manifest["not_ground_truth"] is True
    assert manifest["model"] == model_info
    assert len(manifest["images"]) == 2
    assert [item["frame_index"] for item in manifest["images"]] == [1, 4]
    assert [item["detection_count"] for item in manifest["images"]] == [2, 0]
    assert manifest["images"][0]["detections"][0]["score"] == 0.91
    assert manifest["images"][0]["detections"][1]["score"] == 0.36
    assert all(det["pending_manual_review"] is True for det in manifest["images"][0]["detections"])
    assert manifest["warnings"] == []

    # 原图复制字节不变、原始分辨率保持
    images_dir = output_dir / "images"
    for image_item in manifest["images"]:
        copied = images_dir / image_item["copied_image_filename"]
        assert copied.is_file()
        assert pre._sha256_file(copied) == image_item["source_image_sha256"]
        decoded = cv2.imread(str(copied), cv2.IMREAD_COLOR)
        assert decoded is not None and decoded.shape == (image_item["height"], image_item["width"], 3)
        assert image_item["copied_image_sha256"] == image_item["source_image_sha256"]
        native_path = images_dir / image_item["native_json_filename"]
        assert native_path.is_file()
        assert pre._sha256_file(native_path) == image_item["native_json_sha256"]

    frame1_json = json.loads((images_dir / "demo_cats_frame_000001.json").read_text(encoding="utf-8"))
    assert len(frame1_json["shapes"]) == 2
    assert frame1_json["checked"] is False
    assert all(shape["group_id"] is None for shape in frame1_json["shapes"])
    assert all(shape["review_status"] == "pending" for shape in frame1_json["shapes"])
    frame4_json = json.loads((images_dir / "demo_cats_frame_000004.json").read_text(encoding="utf-8"))
    assert frame4_json["shapes"] == []
    assert (output_dir / "preannotation_manifest.json").is_file()

    # 现有转换器可读取预标注原生 JSON：AI 框进入项目结构但全部保持待确认/unknown，不猜身份/遮挡
    annotation, report = convert.convert_native_annotations(
        images_dir, metadata_path, annotator="tester", allow_missing_native=True
    )
    assert report["native_frames_converted"] == 2
    assert report["blank_frames_preserved"] == 1
    assert report["validation_status"] == "in_progress"
    assert report["objects_converted"] == 2
    assert report["review_status_counts"] == {"pending": 2}
    frame1 = next(frame for frame in annotation["frames"] if frame["frame_index"] == 1)
    assert frame1["visible_cat_count"] == 2
    assert frame1["occlusion_level"] == "unknown"
    assert frame1["review_status"] == "pending"
    for obj in frame1["objects"]:
        assert obj["object_id"] == "unknown"
        assert obj["visibility"] == "unknown"
        assert obj["occluded_by"] == "unknown"
    assert any("group_id 为空" in warning for warning in report["warnings"])
    assert any("visibility 未填写" in warning for warning in report["warnings"])
    assert any("occluded_by 未填写" in warning for warning in report["warnings"])
    assert any("occlusion_level 未填写" in warning for warning in report["warnings"])
    validation = validate.validate_annotations(annotation, metadata)
    assert validation.ok and validation.status == "in_progress"


def test_generate_preannotations_warns_when_degenerate_detection_skipped(tmp_path: Path) -> None:
    study_root, _, _ = _setup_study(tmp_path, frames=[1])
    frames = pre.load_selected_frames([("demo_cats", 1)], study_root=study_root)
    output_dir = tmp_path / "preannot"

    def fake_predict(_image: np.ndarray) -> list[Detection]:
        return [
            Detection(bbox=(5.0, 5.0, 40.0, 30.0), confidence=0.9),
            Detection(bbox=(5.0, 5.0, 5.0, 20.0), confidence=0.8),
        ]

    manifest = pre.generate_preannotations(
        frames, output_dir, fake_predict, model_info={"conf": 0.35}, study_root=study_root
    )
    assert manifest["images"][0]["raw_detection_count"] == 2
    assert manifest["images"][0]["detection_count"] == 1
    assert len(manifest["warnings"]) == 1
    assert "退化/非法框" in manifest["warnings"][0]


def test_generate_preannotations_refuses_overwrite_and_study_dir(tmp_path: Path) -> None:
    study_root, _, _ = _setup_study(tmp_path, frames=[1])
    frames = pre.load_selected_frames([("demo_cats", 1)], study_root=study_root)

    existing = tmp_path / "existing"
    existing.mkdir()
    marker = existing / "keep.txt"
    marker.write_text("keep", encoding="utf-8")
    with pytest.raises(pre.PreannotationError, match="拒绝覆盖"):
        pre.generate_preannotations(frames, existing, lambda _image: [], model_info={}, study_root=study_root)
    assert marker.read_text(encoding="utf-8") == "keep"

    inside_study = study_root / "preannot_inside"
    with pytest.raises(pre.PreannotationError, match="不能位于 B1 occlusion_study 目录内"):
        pre.generate_preannotations(frames, inside_study, lambda _image: [], model_info={}, study_root=study_root)
    assert not inside_study.exists()
    assert not (tmp_path / "preannot").exists()


def test_generate_preannotations_requires_frames(tmp_path: Path) -> None:
    with pytest.raises(pre.PreannotationError, match="没有选中任何候选帧"):
        pre.generate_preannotations([], tmp_path / "out", lambda _image: [], model_info={})
