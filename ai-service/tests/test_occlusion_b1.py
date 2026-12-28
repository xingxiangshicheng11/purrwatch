"""Stage B1 测试：候选帧抽帧工具与人工遮挡标注校验工具（合成视频/合成标注，不依赖真实模型）。"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from app.tracking_main import DEFAULT_CONFIG_PATH, load_tracking_config
from scripts import extract_occlusion_frames as extract
from scripts import validate_occlusion_annotations as validate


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


def _extract_demo(
    tmp_path: Path,
    *,
    video: Path | None = None,
    frames: list[int] | None = None,
    video_key: str = "demo_cats",
    with_template: bool = True,
    subdir: str = "run1",
) -> tuple[Path, Path, Path | None, dict[str, Any]]:
    if video is None:
        video = _write_video(tmp_path / "demo cats.mp4")
    if frames is None:
        frames = [1, 4, 7]
    root = tmp_path / subdir
    output_dir = root / "extracted_frames" / video_key
    metadata_path = root / "metadata" / f"{video_key}.json"
    template_path = root / "annotations" / f"{video_key}.json" if with_template else None
    metadata = extract.extract_frames(
        video,
        output_dir=output_dir,
        metadata_path=metadata_path,
        video_key=video_key,
        annotation_template_path=template_path,
        frames=frames,
    )
    return output_dir, metadata_path, template_path, metadata


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _completed_annotation(template: dict[str, Any]) -> dict[str, Any]:
    annotation = copy.deepcopy(template)
    for frame in annotation["frames"]:
        idx = frame["frame_index"]
        frame["annotator"] = "tester"
        frame["review_status"] = "reviewed"
        frame["occlusion_level"] = "none"
        frame["notes"] = "人工测试标注"
        if idx == 4:
            frame["visible_cat_count"] = 2
            frame["occlusion_level"] = "medium"
            frame["objects"] = [
                {
                    "object_id": "cat_01",
                    "bbox": [5, 5, 40, 50],
                    "visibility": "visible",
                    "occluded_by": None,
                },
                {
                    "object_id": "cat_02",
                    "bbox": [25, 10, 70, 55],
                    "visibility": "partial",
                    "occluded_by": "cat_01",
                },
            ]
        else:
            frame["visible_cat_count"] = 1
            frame["objects"] = [
                {
                    "object_id": "cat_01",
                    "bbox": [10, 8, 45, 52],
                    "visibility": "visible",
                    "occluded_by": None,
                }
            ]
    return annotation


# ---------------------------------------------------------------------------
# 抽帧工具：四种模式、时间戳、原始分辨率、元数据、防覆盖、错误处理
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("kwargs", "expected_frames", "expected_mode", "expected_interval"),
    [
        ({"interval": 3}, [1, 4, 7, 10], "interval", 3),
        ({"frames": [2, 5, 10]}, [2, 5, 10], "frames", None),
        ({"frame_ranges": [(3, 5), (9, 10)]}, [3, 4, 5, 9, 10], "frame_ranges", None),
        ({"time_range_s": (0.3, 0.7)}, [4, 5, 6, 7, 8], "time_range", 1),
        ({"interval": 2, "time_range_s": (0.3, 0.7)}, [4, 6, 8], "time_range", 2),
    ],
)
def test_four_extraction_modes(
    tmp_path: Path,
    kwargs: dict[str, Any],
    expected_frames: list[int],
    expected_mode: str,
    expected_interval: int | None,
) -> None:
    video = _write_video(tmp_path / "demo cats.mp4")
    output_dir = tmp_path / "out"
    metadata_path = tmp_path / "meta" / "demo_cats.json"
    metadata = extract.extract_frames(
        video,
        output_dir=output_dir,
        metadata_path=metadata_path,
        video_key="demo_cats",
        **kwargs,
    )
    assert [item["frame_index"] for item in metadata["frames"]] == expected_frames
    assert metadata["selection"]["mode"] == expected_mode
    assert metadata["selection"]["interval"] == expected_interval
    assert metadata["selection"]["selected_frame_count"] == len(expected_frames)
    assert sorted(p.name for p in output_dir.glob("*.png")) == sorted(
        f"demo_cats_frame_{frame:06d}.png" for frame in expected_frames
    )


def test_timestamp_first_frame_zero_and_formula(tmp_path: Path) -> None:
    video = _write_video(tmp_path / "demo.mp4", frames=10, fps=10.0)
    metadata = extract.extract_frames(
        video,
        output_dir=tmp_path / "out",
        metadata_path=tmp_path / "meta.json",
        frames=[1, 2, 5, 10],
    )
    timestamps = {item["frame_index"]: item["timestamp_ms"] for item in metadata["frames"]}
    assert timestamps == {1: 0, 2: 100, 5: 400, 10: 900}
    for item in metadata["frames"]:
        assert item["timestamp_ms"] == round((item["frame_index"] - 1) * 1000 / 10.0)
    assert metadata["fps"] == 10.0


def test_original_resolution_png_and_metadata(tmp_path: Path) -> None:
    video = _write_video(tmp_path / "demo cats.mp4", frames=6, width=100, height=50, fps=8.0)
    output_dir = tmp_path / "out"
    metadata_path = tmp_path / "meta" / "demo_cats.json"
    template_path = tmp_path / "ann" / "demo_cats.json"
    metadata = extract.extract_frames(
        video,
        output_dir=output_dir,
        metadata_path=metadata_path,
        video_key="demo_cats",
        annotation_template_path=template_path,
        frames=[1, 6],
    )
    assert metadata["width"] == 100
    assert metadata["height"] == 50
    assert metadata["total_frames"] == 6
    assert metadata["video"] == "demo cats.mp4"
    assert metadata["timestamp_formula"] == "round((frame_index - 1) * 1000 / fps)"
    for item in metadata["frames"]:
        png = output_dir / item["filename"]
        assert png.is_file()
        image = cv2.imread(str(png))
        assert image is not None and image.shape == (50, 100, 3)  # 原始分辨率，不缩放
        assert item["width"] == 100 and item["height"] == 50
        assert item["file_size_bytes"] == png.stat().st_size
        assert item["sha256"] == hashlib.sha256(png.read_bytes()).hexdigest()
        assert item["timestamp_ms"] == round((item["frame_index"] - 1) * 1000 / 8.0)
    loaded = _load(metadata_path)
    assert loaded == metadata
    assert metadata["frames"][0]["timestamp_ms"] == 0
    assert metadata["frames"][0]["filename"] == "demo_cats_frame_000001.png"
    assert metadata["video_sha256"] == hashlib.sha256(video.read_bytes()).hexdigest()

    template = _load(template_path)
    assert template["video"] == "demo cats.mp4"
    assert len(template["frames"]) == 2
    for frame in template["frames"]:
        assert frame["video"] == "demo cats.mp4"
        assert frame["objects"] == []
        assert frame["visible_cat_count"] is None
        assert frame["annotator"] == ""
        assert frame["review_status"] == "pending"
        assert frame["occlusion_level"] == "unknown"
        assert frame["notes"] == ""
        assert frame["image_filename"].endswith(".png")


def test_extraction_refuses_overwrite_of_any_target(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    video = _write_video(tmp_path / "demo.mp4")
    output_dir = tmp_path / "out"
    metadata_path = tmp_path / "meta.json"
    template_path = tmp_path / "ann.json"
    metadata = extract.extract_frames(
        video,
        output_dir=output_dir,
        metadata_path=metadata_path,
        annotation_template_path=template_path,
        frames=[1, 2],
    )
    first_png = output_dir / metadata["frames"][0]["filename"]
    first_hash = hashlib.sha256(first_png.read_bytes()).hexdigest()
    meta_hash = hashlib.sha256(metadata_path.read_bytes()).hexdigest()

    # 已存在输出目录：拒绝覆盖
    assert (
        extract.main(
            [
                "--video",
                str(video),
                "--output-dir",
                str(output_dir),
                "--metadata",
                str(tmp_path / "meta2.json"),
                "--frames",
                "1,2",
            ]
        )
        == 2
    )
    assert "拒绝覆盖" in capsys.readouterr().err
    assert hashlib.sha256(first_png.read_bytes()).hexdigest() == first_hash

    # 已存在元数据文件：拒绝覆盖
    assert (
        extract.main(
            [
                "--video",
                str(video),
                "--output-dir",
                str(tmp_path / "out2"),
                "--metadata",
                str(metadata_path),
                "--frames",
                "1,2",
            ]
        )
        == 2
    )
    assert "拒绝覆盖" in capsys.readouterr().err
    assert hashlib.sha256(metadata_path.read_bytes()).hexdigest() == meta_hash

    # 已存在标注模板：拒绝覆盖
    assert (
        extract.main(
            [
                "--video",
                str(video),
                "--output-dir",
                str(tmp_path / "out3"),
                "--metadata",
                str(tmp_path / "meta3.json"),
                "--annotation-template",
                str(template_path),
                "--frames",
                "1,2",
            ]
        )
        == 2
    )
    assert "拒绝覆盖" in capsys.readouterr().err
    assert not (tmp_path / "out3").exists()


def test_extraction_rejects_invalid_video_and_illegal_frames(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    video = _write_video(tmp_path / "demo.mp4")
    bad_video = tmp_path / "bad.mp4"
    bad_video.write_bytes(b"not a valid mp4")

    def run(args: list[str]) -> int:
        return extract.main(args)

    # 缺失视频
    assert (
        run(
            [
                "--video",
                str(tmp_path / "missing.mp4"),
                "--output-dir",
                str(tmp_path / "o1"),
                "--metadata",
                str(tmp_path / "m1.json"),
                "--frames",
                "1",
            ]
        )
        == 2
    )
    assert "错误" in capsys.readouterr().err
    # 损坏视频
    assert (
        run(
            [
                "--video",
                str(bad_video),
                "--output-dir",
                str(tmp_path / "o2"),
                "--metadata",
                str(tmp_path / "m2.json"),
                "--frames",
                "1",
            ]
        )
        == 2
    )
    assert "错误" in capsys.readouterr().err
    # 帧号越界 / 0 / 非数字
    for bad_frames in ("0", "11", "1,abc", "1.5"):
        assert (
            run(
                [
                    "--video",
                    str(video),
                    "--output-dir",
                    str(tmp_path / f"o_{bad_frames.replace(',', '_')}"),
                    "--metadata",
                    str(tmp_path / f"m_{bad_frames.replace(',', '_')}.json"),
                    "--frames",
                    bad_frames,
                ]
            )
            == 2
        )
        assert "错误" in capsys.readouterr().err
    # 非法间隔 / 冲突模式 / 缺少选帧参数
    for index, args in enumerate(
        (
            ["--video", str(video), "--interval", "0"],
            ["--video", str(video), "--interval", "-2"],
            ["--video", str(video), "--interval", "2", "--frames", "1,2"],
            ["--video", str(video), "--frame-range", "5:3"],
            ["--video", str(video), "--frame-range", "5:99"],
            ["--video", str(video), "--time-range", "2:1"],
            ["--video", str(video), "--time-range", "0.1:2.0", "--frames", "1"],
            ["--video", str(video)],
        )
    ):
        out_dir = tmp_path / f"bad_{index}"
        full = args + ["--output-dir", str(out_dir), "--metadata", str(out_dir.with_suffix(".json"))]
        assert run(full) == 2
        assert "错误" in capsys.readouterr().err
        assert not out_dir.exists()


def test_select_frames_helper_validates_time_range_and_bounds() -> None:
    assert extract.select_frames(10, 10.0, interval=4) == [1, 5, 9]
    assert extract.select_frames(10, 10.0, frames=[10, 2, 2]) == [2, 10]
    assert extract.select_frames(10, 10.0, frame_ranges=[(2, 4), (8, 9)]) == [2, 3, 4, 8, 9]
    assert extract.select_frames(10, 10.0, time_range_s=(0.2, 0.45)) == [3, 4, 5]
    assert extract.select_frames(10, 10.0, interval=2, time_range_s=(0.2, 0.65)) == [3, 5, 7]
    with pytest.raises(ValueError):
        extract.select_frames(10, 10.0, frames=[0])
    with pytest.raises(ValueError):
        extract.select_frames(10, 10.0, frame_ranges=[(0, 3)])
    with pytest.raises(ValueError):
        extract.select_frames(10, 10.0, time_range_s=(5.0, 6.0))


def test_extract_main_cli_success_outputs_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    video = _write_video(tmp_path / "demo cats.mp4")
    out_dir = tmp_path / "frames"
    meta = tmp_path / "metadata" / "demo_cats.json"
    code = extract.main(
        [
            "--video",
            str(video),
            "--video-key",
            "demo_cats",
            "--output-dir",
            str(out_dir),
            "--metadata",
            str(meta),
            "--frames",
            "1,5",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["frame_count"] == 2
    assert payload["metadata"] == str(meta)
    assert (out_dir / "demo_cats_frame_000001.png").is_file()
    assert (out_dir / "demo_cats_frame_000005.png").is_file()


# ---------------------------------------------------------------------------
# 标注校验工具
# ---------------------------------------------------------------------------
def test_blank_template_is_valid_and_distinct_from_annotated(tmp_path: Path) -> None:
    _, metadata_path, template_path, _ = _extract_demo(tmp_path)
    metadata = _load(metadata_path)
    template = _load(template_path)
    assert template_path is not None

    result = validate.validate_annotations(template, metadata)
    assert result.ok and result.status == "blank_template"
    assert result.total_frames == 3 and result.blank_frames == 3
    assert result.annotated_frames == 0 and result.reviewed_frames == 0

    # 空白模板不能满足 --require-complete
    not_complete = validate.validate_annotations(template, metadata, require_complete=True)
    assert not not_complete.ok and "空白模板帧" in "\n".join(not_complete.errors)

    # 完成标注（仍有一帧 pending -> annotated）与全部 reviewed
    annotated = _completed_annotation(template)
    annotated["frames"][0]["review_status"] = "pending"
    result_annotated = validate.validate_annotations(annotated, metadata)
    assert result_annotated.ok and result_annotated.status == "annotated"
    assert result_annotated.annotated_frames == 3 and result_annotated.reviewed_frames == 2
    assert validate.validate_annotations(annotated, metadata, require_complete=True).ok
    reviewed_required = validate.validate_annotations(annotated, metadata, require_reviewed=True)
    assert not reviewed_required.ok and "review_status=reviewed" in "\n".join(reviewed_required.errors)

    reviewed = _completed_annotation(template)
    result_reviewed = validate.validate_annotations(reviewed, metadata, require_complete=True, require_reviewed=True)
    assert result_reviewed.ok and result_reviewed.status == "reviewed"
    assert result_reviewed.reviewed_frames == 3

    # 混合空白与非空 -> in_progress
    progress = copy.deepcopy(reviewed)
    progress["frames"][1] = copy.deepcopy(template["frames"][1])
    result_progress = validate.validate_annotations(progress, metadata)
    assert result_progress.ok and result_progress.status == "in_progress"
    assert result_progress.blank_frames == 1 and result_progress.annotated_frames == 2


def test_annotation_cli_blank_template_and_errors(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, metadata_path, template_path, _ = _extract_demo(tmp_path)
    assert template_path is not None
    code = validate.main(["--annotations", str(template_path), "--metadata", str(metadata_path)])
    out = capsys.readouterr().out
    assert code == 0 and "blank_template" in out and "[OK]" in out

    code_json = validate.main(["--annotations", str(template_path), "--metadata", str(metadata_path), "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert code_json == 0 and payload["ok"] is True and payload["status"] == "blank_template"

    bad = _load(template_path)
    bad["frames"][0]["objects"] = [
        {"object_id": "cat_1", "bbox": [1, 1, 2, 2], "visibility": "visible", "occluded_by": None}
    ]
    bad_path = tmp_path / "bad.json"
    bad_path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    code_bad = validate.main(["--annotations", str(bad_path), "--metadata", str(metadata_path)])
    captured = capsys.readouterr()
    assert code_bad == 2 and "错误" in captured.err and "object_id" in captured.err


def test_metadata_inference_from_study_layout(tmp_path: Path) -> None:
    _, metadata_path, template_path, _ = _extract_demo(tmp_path)
    assert template_path is not None
    study = tmp_path / "study"
    (study / "annotations").mkdir(parents=True)
    (study / "metadata").mkdir(parents=True)
    (study / "metadata" / "demo_cats.json").write_bytes(metadata_path.read_bytes())
    ann_target = study / "annotations" / "demo_cats.json"
    ann_target.write_bytes(template_path.read_bytes())
    code = validate.main(["--annotations", str(ann_target)])
    assert code == 0


@pytest.mark.parametrize(
    ("mutate", "expected_error"),
    [
        (lambda a, m: a.update({"video": "wrong.mp4"}), "video"),
        (lambda a, m: a["frames"][0].update({"video": "wrong.mp4"}), ".video"),
        (lambda a, m: a["frames"][0].pop("notes"), "缺少必填字段 notes"),
        (lambda a, m: a["frames"][0].pop("image_filename"), "缺少必填字段 image_filename"),
        (lambda a, m: a["frames"][0]["objects"][0].pop("bbox"), "缺少必填字段 bbox"),
        (lambda a, m: a["frames"][0]["objects"][0].pop("occluded_by"), "缺少必填字段 occluded_by"),
        (lambda a, m: a["frames"][0].update({"frame_index": 999}), "不存在"),
        (lambda a, m: a["frames"][1].update({"frame_index": a["frames"][0]["frame_index"]}), "重复"),
        (lambda a, m: a["frames"][0].update({"timestamp_ms": 123}), "timestamp_ms"),
        (lambda a, m: a["frames"][0].update({"image_filename": "other.png"}), "image_filename"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"object_id": "cat_1"}), "object_id"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"object_id": "1"}), "object_id"),
        (lambda a, m: a["frames"][1]["objects"][1].update({"object_id": "cat_01"}), "重复"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"bbox": [1, 2, 3]}), "bbox"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"bbox": [10, 10, "x", 20]}), "bbox"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"bbox": [20, 10, 10, 20]}), "x1 < x2"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"bbox": [-1, 5, 20, 20]}), "超出图片边界"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"bbox": [5, 5, 81, 20]}), "超出图片边界"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"bbox": [5, 5, float("nan"), 20]}), "bbox"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"visibility": "occluded"}), "visibility"),
        (lambda a, m: a["frames"][0].update({"occlusion_level": "partial"}), "occlusion_level"),
        (lambda a, m: a["frames"][0].update({"review_status": "approved"}), "review_status"),
        (lambda a, m: a["frames"][0].update({"annotator": "   "}), "annotator"),
        (lambda a, m: a["frames"][0].update({"visible_cat_count": 2}), "visible_cat_count"),
        (lambda a, m: a["frames"][0].update({"visible_cat_count": "1"}), "visible_cat_count"),
        (lambda a, m: a["frames"][0].update({"objects": "bad"}), "objects"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"occluded_by": "cat_01"}), "不能指向自身"),
        (lambda a, m: a["frames"][0]["objects"][0].update({"occluded_by": "cat_99x"}), "occluded_by"),
        (lambda a, m: a["frames"].pop(), "缺少元数据中的候选帧"),
    ],
)
def test_invalid_annotations_are_rejected_with_clear_errors(
    tmp_path: Path,
    mutate: Any,
    expected_error: str,
) -> None:
    _, metadata_path, template_path, _ = _extract_demo(tmp_path)
    assert template_path is not None
    metadata = _load(metadata_path)
    annotation = _completed_annotation(_load(template_path))
    mutate(annotation, metadata)
    result = validate.validate_annotations(annotation, metadata)
    assert not result.ok
    assert expected_error in "\n".join(result.errors), result.errors
    assert result.status == "invalid"


def test_missing_or_extra_frames_and_non_object_root(tmp_path: Path) -> None:
    _, metadata_path, template_path, _ = _extract_demo(tmp_path)
    assert template_path is not None
    metadata = _load(metadata_path)
    template = _load(template_path)

    extra = _completed_annotation(template)
    extra["frames"].append(copy.deepcopy(extra["frames"][0]))
    extra["frames"][-1]["frame_index"] = 999
    assert "不存在" in "\n".join(validate.validate_annotations(extra, metadata).errors)

    result = validate.validate_annotations([], metadata)
    assert not result.ok and "根节点" in "\n".join(result.errors)


def test_official_tracking_conf_remains_035() -> None:
    cfg = load_tracking_config(DEFAULT_CONFIG_PATH)
    assert cfg.conf == 0.35
    assert cfg.tracker == "bytetrack.yaml"
