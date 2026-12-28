"""Stage B1.1 测试：X-AnyLabeling 原生标注 -> 项目标注 JSON 的确定性转换。

全部样例均为临时目录中的合成视频/合成标注，不读写 outputs/occlusion_study 下的正式真值。
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest
import yaml

from scripts import convert_xanylabeling_annotations as convert
from scripts import extract_occlusion_frames as extract
from scripts import validate_occlusion_annotations as validate

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_ATTRS = object()


def _write_video(path: Path, *, frames: int = 10, width: int = 80, height: int = 60, fps: float = 10.0) -> Path:
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    assert writer.isOpened(), f"无法创建合成测试视频: {path}"
    try:
        for index in range(frames):
            color = ((index * 19) % 256, (index * 29) % 256, (index * 41) % 256)
            writer.write(np.full((height, width, 3), color, dtype=np.uint8))
    finally:
        writer.release()
    return path


def _setup_study(
    tmp_path: Path,
    *,
    frames: list[int] | None = None,
    subdir: str = "study",
    video_key: str = "demo_cats",
) -> dict[str, Any]:
    frames = frames or [1, 4, 7]
    video = _write_video(tmp_path / "demo cats.mp4", frames=10, width=80, height=60, fps=10.0)
    root = tmp_path / subdir
    output_dir = root / "extracted_frames" / video_key
    metadata_path = root / "metadata" / f"{video_key}.json"
    template_path = root / "annotations" / f"{video_key}.json"
    metadata = extract.extract_frames(
        video,
        output_dir=output_dir,
        metadata_path=metadata_path,
        video_key=video_key,
        annotation_template_path=template_path,
        frames=frames,
    )
    native_dir = root / "xanylabeling_exports" / video_key / "images"
    native_dir.mkdir(parents=True)
    return {
        "root": root,
        "native_dir": native_dir,
        "metadata_path": metadata_path,
        "template_path": template_path,
        "metadata": metadata,
    }


def _shape(
    points: list[list[float]] | None = None,
    *,
    label: str = "cat",
    group_id: Any = 1,
    attributes: Any = _DEFAULT_ATTRS,
    **overrides: Any,
) -> dict[str, Any]:
    if points is None:
        points = [[5, 5], [40, 5], [40, 50], [5, 50]]
    if attributes is _DEFAULT_ATTRS:
        attributes = {"visibility": "visible", "occluded_by": "none"}
    shape: dict[str, Any] = {
        "label": label,
        "score": None,
        "points": points,
        "group_id": group_id,
        "description": "",
        "difficult": False,
        "shape_type": "rectangle",
        "flags": {},
        "attributes": attributes,
        "review_status": "pending",
    }
    shape.update(overrides)
    return shape


def _native(
    image_filename: str,
    width: int,
    height: int,
    shapes: list[dict[str, Any]] | None = None,
    *,
    flags: dict[str, Any] | None = None,
    checked: Any = False,
    description: str = "",
    version: str = "4.3.5",
    image_path: str | None = None,
) -> dict[str, Any]:
    return {
        "version": version,
        "flags": flags if flags is not None else {},
        "checked": checked,
        "shapes": shapes if shapes is not None else [],
        "imagePath": image_path if image_path is not None else image_filename,
        "imageData": None,
        "imageHeight": height,
        "imageWidth": width,
        "description": description,
    }


def _frame_meta(study: dict[str, Any], frame_index: int) -> dict[str, Any]:
    for item in study["metadata"]["frames"]:
        if item["frame_index"] == frame_index:
            return item
    raise AssertionError(f"frame_index={frame_index} 不在合成元数据中")


def _write_frame(study: dict[str, Any], frame_index: int, native: dict[str, Any]) -> Path:
    frame_meta = _frame_meta(study, frame_index)
    path = study["native_dir"] / f"{Path(frame_meta['filename']).stem}.json"
    path.write_text(json.dumps(native, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _baseline_natives(study: dict[str, Any]) -> dict[int, dict[str, Any]]:
    width, height = study["metadata"]["width"], study["metadata"]["height"]
    return {
        1: _native(
            _frame_meta(study, 1)["filename"],
            width,
            height,
            [_shape([[5, 5], [40, 5], [40, 50], [5, 50]], group_id=1, description="左侧猫")],
            flags={"occlusion_none": True},
            checked=True,
            description="人工备注：左猫清晰",
        ),
        4: _native(
            _frame_meta(study, 4)["filename"],
            width,
            height,
            [
                _shape(
                    [[40, 50], [5, 5], [40, 5], [5, 50]],
                    group_id=1,
                    attributes={"visibility": "partial", "occluded_by": "none"},
                ),
                _shape(
                    [[25, 10], [70, 55], [70, 10], [25, 55]],
                    group_id=2,
                    attributes={"visibility": "heavy", "occluded_by": "cat_01"},
                ),
            ],
            flags={"occlusion_high": True},
            checked=False,
        ),
        7: _native(
            _frame_meta(study, 7)["filename"],
            width,
            height,
            [],
            flags={"occlusion_none": True},
            checked="failed",
        ),
    }


def _write_baseline(study: dict[str, Any]) -> dict[int, dict[str, Any]]:
    natives = _baseline_natives(study)
    for frame_index, native in natives.items():
        _write_frame(study, frame_index, native)
    return natives


def _frame_by_index(annotation: dict[str, Any], frame_index: int) -> dict[str, Any]:
    for frame in annotation["frames"]:
        if frame["frame_index"] == frame_index:
            return frame
    raise AssertionError(f"frame_index={frame_index} 不在转换结果中")


# ---------------------------------------------------------------------------
# 主流程：字段映射、校验器兼容、CLI 与防覆盖
# ---------------------------------------------------------------------------
def test_baseline_conversion_maps_all_fields(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="  tester  "
    )

    assert annotation["schema_version"] == "1.0"
    assert annotation["video"] == "demo cats.mp4"
    assert annotation["video_key"] == "demo_cats"
    assert [frame["frame_index"] for frame in annotation["frames"]] == [1, 4, 7]

    frame1 = _frame_by_index(annotation, 1)
    meta1 = _frame_meta(study, 1)
    assert frame1["video"] == study["metadata"]["video"]
    assert frame1["timestamp_ms"] == meta1["timestamp_ms"] == 0
    assert frame1["image_filename"] == meta1["filename"]
    assert frame1["annotator"] == "tester"
    assert frame1["visible_cat_count"] == 1
    assert frame1["occlusion_level"] == "none"
    assert frame1["review_status"] == "reviewed"
    assert frame1["objects"] == [
        {
            "object_id": "cat_01",
            "bbox": [5.0, 5.0, 40.0, 50.0],
            "visibility": "visible",
            "occluded_by": None,
        }
    ]
    assert "[image] description: 人工备注：左猫清晰" in frame1["notes"]
    assert "[shape#1 cat_01] description: 左侧猫" in frame1["notes"]

    frame4 = _frame_by_index(annotation, 4)
    assert frame4["timestamp_ms"] == meta1["timestamp_ms"] + 300
    assert frame4["visible_cat_count"] == 2
    assert frame4["occlusion_level"] == "high"
    assert frame4["review_status"] == "pending"
    assert frame4["objects"] == [
        {
            "object_id": "cat_01",
            "bbox": [5.0, 5.0, 40.0, 50.0],
            "visibility": "partial",
            "occluded_by": None,
        },
        {
            "object_id": "cat_02",
            "bbox": [25.0, 10.0, 70.0, 55.0],
            "visibility": "heavy",
            "occluded_by": "cat_01",
        },
    ]

    frame7 = _frame_by_index(annotation, 7)
    assert frame7["visible_cat_count"] == 0
    assert frame7["objects"] == []
    assert frame7["occlusion_level"] == "none"
    assert frame7["review_status"] == "uncertain"
    assert frame7["notes"] == ""
    assert not validate.is_blank_frame(frame7)
    assert validate.is_blank_frame(_blank_expected(study, 7))

    validation = validate.validate_annotations(annotation, study["metadata"], require_complete=True)
    assert validation.ok, validation.errors
    assert validation.status == "annotated"
    assert validation.annotated_frames == 3
    assert validation.blank_frames == 0
    assert validation.reviewed_frames == 1

    assert report["video"] == "demo cats.mp4"
    assert report["native_versions"] == ["4.3.5"]
    assert report["frames_total"] == 3
    assert report["native_frames_converted"] == 3
    assert report["blank_frames_preserved"] == 0
    assert report["objects_converted"] == 3
    assert report["occlusion_level_counts"] == {"high": 1, "none": 2}
    assert report["review_status_counts"] == {"pending": 1, "reviewed": 1, "uncertain": 1}
    assert report["validation_status"] == "annotated"
    assert report["validation_warnings"] == []
    assert report["warnings"] == []


def _blank_expected(study: dict[str, Any], frame_index: int) -> dict[str, Any]:
    meta = _frame_meta(study, frame_index)
    return {
        "video": study["metadata"]["video"],
        "frame_index": frame_index,
        "timestamp_ms": meta["timestamp_ms"],
        "image_filename": meta["filename"],
        "visible_cat_count": None,
        "occlusion_level": "unknown",
        "objects": [],
        "annotator": "",
        "review_status": "pending",
        "notes": "",
    }


def test_cli_writes_converted_annotation_and_validator_accepts(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    template_hash = hashlib.sha256(study["template_path"].read_bytes()).hexdigest()
    native_hashes = {
        frame_index: hashlib.sha256(
            (study["native_dir"] / f"demo_cats_frame_{frame_index:06d}.json").read_bytes()
        ).hexdigest()
        for frame_index in natives
    }

    code = convert.main(
        [
            "--annotations-dir",
            str(study["native_dir"]),
            "--metadata",
            str(study["metadata_path"]),
            "--annotator",
            "tester",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    payload = json.loads(captured.out)
    output_path = study["root"] / "converted_annotations" / "demo_cats.json"
    assert payload["output"] == str(output_path)
    assert payload["native_frames_converted"] == 3
    assert payload["validation_status"] == "annotated"
    assert output_path.is_file()
    written = json.loads(output_path.read_text(encoding="utf-8"))
    assert len(written["frames"]) == 3
    assert validate.validate_annotations(written, study["metadata"]).ok

    # 转换结果可直接被现有校验器 CLI 按 study 布局推断出 metadata 并通过
    code_validate = validate.main(["--annotations", str(output_path), "--json"])
    captured_validate = capsys.readouterr()
    assert code_validate == 0, captured_validate.err
    validate_payload = json.loads(captured_validate.out)
    assert validate_payload["ok"] is True
    assert validate_payload["status"] == "annotated"

    # 原始空白模板与原生标注文件未被修改
    assert hashlib.sha256(study["template_path"].read_bytes()).hexdigest() == template_hash
    for frame_index, digest in native_hashes.items():
        native_path = study["native_dir"] / f"demo_cats_frame_{frame_index:06d}.json"
        assert hashlib.sha256(native_path.read_bytes()).hexdigest() == digest

    # 再次运行：拒绝覆盖已有转换结果
    output_hash = hashlib.sha256(output_path.read_bytes()).hexdigest()
    assert (
        convert.main(
            [
                "--annotations-dir",
                str(study["native_dir"]),
                "--metadata",
                str(study["metadata_path"]),
                "--annotator",
                "tester",
            ]
        )
        == 2
    )
    assert "拒绝覆盖" in capsys.readouterr().err
    assert hashlib.sha256(output_path.read_bytes()).hexdigest() == output_hash


def test_cli_refuses_protected_output_directories(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    template_hash = hashlib.sha256(study["template_path"].read_bytes()).hexdigest()

    base_args = [
        "--annotations-dir",
        str(study["native_dir"]),
        "--metadata",
        str(study["metadata_path"]),
        "--annotator",
        "tester",
    ]

    # 覆盖空白模板
    assert convert.main([*base_args, "--output", str(study["template_path"])]) == 2
    assert "拒绝覆盖" in capsys.readouterr().err
    assert hashlib.sha256(study["template_path"].read_bytes()).hexdigest() == template_hash

    # 写入正式 annotations/ 目录（即便文件尚不存在也拒绝）
    new_template = study["template_path"].parent / "another_video.json"
    assert convert.main([*base_args, "--output", str(new_template)]) == 2
    assert "正式空白模板目录" in capsys.readouterr().err
    assert not new_template.exists()

    # 写入原生标注目录
    inside_native = study["native_dir"] / "converted.json"
    assert convert.main([*base_args, "--output", str(inside_native)]) == 2
    assert "原生标注目录内" in capsys.readouterr().err
    assert not inside_native.exists()


# ---------------------------------------------------------------------------
# 缺失字段：明确报错或保持待补充
# ---------------------------------------------------------------------------
def test_missing_native_errors_by_default_and_can_preserve_as_blank(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    study = _setup_study(tmp_path)
    natives = _baseline_natives(study)
    _write_frame(study, 1, natives[1])

    with pytest.raises(convert.ConversionError) as excinfo:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    message = str(excinfo.value)
    assert "缺少 2 个候选帧的原生标注 JSON" in message
    assert "demo_cats_frame_000004.png" in message
    assert "demo_cats_frame_000007.png" in message
    assert "--allow-missing-native" in message

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester", allow_missing_native=True
    )
    assert report["frames_total"] == 3
    assert report["native_frames_converted"] == 1
    assert report["blank_frames_preserved"] == 2
    assert report["validation_status"] == "in_progress"
    assert _frame_by_index(annotation, 1)["annotator"] == "tester"
    for frame_index in (4, 7):
        frame = _frame_by_index(annotation, frame_index)
        assert frame == _blank_expected(study, frame_index)
        assert validate.is_blank_frame(frame)

    validation = validate.validate_annotations(annotation, study["metadata"])
    assert validation.ok and validation.status == "in_progress"
    assert validation.blank_frames == 2 and validation.annotated_frames == 1
    assert not validate.validate_annotations(annotation, study["metadata"], require_complete=True).ok

    code = convert.main(
        [
            "--annotations-dir",
            str(study["native_dir"]),
            "--metadata",
            str(study["metadata_path"]),
            "--annotator",
            "tester",
            "--allow-missing-native",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    payload = json.loads(captured.out)
    assert payload["blank_frames_preserved"] == 2
    assert payload["validation_status"] == "in_progress"
    output_path = Path(payload["output"])
    output = json.loads(output_path.read_text(encoding="utf-8"))
    assert output["frames"][0] == _frame_by_index(annotation, 1)
    assert output["frames"][1] == _blank_expected(study, 4)
    assert output["frames"][2] == _blank_expected(study, 7)

    assert validate.main(["--annotations", str(output_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "in_progress"


@pytest.mark.parametrize("annotator", ["", "   ", None])
def test_annotator_is_required_and_never_guessed(tmp_path: Path, annotator: Any) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    with pytest.raises(convert.ConversionError, match="annotator"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator=annotator)


@pytest.mark.parametrize("attributes", [{}, None])
def test_missing_visibility_occluded_by_and_occlusion_level_become_unknown(tmp_path: Path, attributes: Any) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    native1["flags"] = {}
    native1["shapes"][0]["attributes"] = attributes
    _write_frame(study, 1, native1)

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame1 = _frame_by_index(annotation, 1)
    assert frame1["occlusion_level"] == "unknown"
    assert frame1["objects"][0]["visibility"] == "unknown"
    assert frame1["objects"][0]["occluded_by"] == "unknown"
    assert frame1["visible_cat_count"] == 1

    joined = "\n".join(report["warnings"])
    assert "visibility 未填写，置为 unknown" in joined
    assert "occluded_by 未填写，置为 unknown" in joined
    assert "occlusion_level 未填写，置为 unknown" in joined
    assert "存在 visibility=unknown 的对象" in joined
    assert "存在 occluded_by=unknown 的对象" in joined
    assert "occlusion_level=unknown" in joined
    assert report["occlusion_level_counts"] == {"high": 1, "none": 1, "unknown": 1}
    assert validate.validate_annotations(annotation, study["metadata"]).ok


# ---------------------------------------------------------------------------
# 身份 group_id / occluded_by / occlusion_level 映射
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("group_id", "expected_object_id", "warns"),
    [
        (1, "cat_01", False),
        (0, "cat_00", False),
        (12, "cat_12", False),
        (None, "unknown", True),
    ],
)
def test_group_id_maps_to_object_id(tmp_path: Path, group_id: Any, expected_object_id: str, warns: bool) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    native1["shapes"][0]["group_id"] = group_id
    _write_frame(study, 1, native1)

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame1 = _frame_by_index(annotation, 1)
    assert frame1["objects"][0]["object_id"] == expected_object_id
    if warns:
        assert any("group_id 为空" in warning for warning in report["warnings"])
    else:
        assert report["warnings"] == []
    assert validate.validate_annotations(annotation, study["metadata"]).ok


@pytest.mark.parametrize("group_id", [True, -1, 1.5, "1", [1]])
def test_invalid_group_id_is_rejected(tmp_path: Path, group_id: Any) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    natives[1]["shapes"][0]["group_id"] = group_id
    _write_frame(study, 1, natives[1])
    with pytest.raises(convert.ConversionError, match="group_id 必须为非负整数或 null"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")


def test_duplicate_group_id_rejected_by_existing_validator(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    natives[4]["shapes"][1]["group_id"] = 1
    natives[4]["shapes"][1]["attributes"] = {"visibility": "visible", "occluded_by": "none"}
    _write_frame(study, 4, natives[4])
    with pytest.raises(convert.ConversionError, match="同一帧内重复"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("none", None),
        ("null", None),
        ("no", None),
        ("other", "other"),
        ("unknown", "unknown"),
        ("cat_02", "cat_02"),
        ("CAT_02", "cat_02"),
        ("2", "cat_02"),
        (2, "cat_02"),
    ],
)
def test_occluded_by_valid_values(tmp_path: Path, value: Any, expected: str | None) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native4 = natives[4]
    native4["shapes"][0]["attributes"] = {"visibility": "visible", "occluded_by": value}
    native4["shapes"][1]["attributes"] = {"visibility": "visible", "occluded_by": "none"}
    _write_frame(study, 4, native4)

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame4 = _frame_by_index(annotation, 4)
    assert frame4["objects"][0]["occluded_by"] == expected
    if value == "unknown":
        assert any("存在 occluded_by=unknown 的对象" in warning for warning in report["warnings"])
    else:
        assert not any("occluded_by=unknown" in warning for warning in report["warnings"])
    assert validate.validate_annotations(annotation, study["metadata"]).ok


@pytest.mark.parametrize(
    ("value", "expected_error"),
    [
        (1, "不能指向自身"),
        ("1", "不能指向自身"),
        ("cat_01", "不能指向自身"),
        ("cat_99", "未在本帧其他已标注对象中出现"),
        ("dog", "非法"),
        ("cat_1", "非法"),
        (True, "不能为布尔值"),
        (-1, "不能为负"),
        (2.5, "格式不支持"),
        ([2], "至少需要 2 个"),
    ],
)
def test_occluded_by_invalid_values(tmp_path: Path, value: Any, expected_error: str) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native4 = natives[4]
    native4["shapes"][0]["attributes"] = {"visibility": "visible", "occluded_by": value}
    native4["shapes"][1]["attributes"] = {"visibility": "visible", "occluded_by": "none"}
    _write_frame(study, 4, native4)
    with pytest.raises(convert.ConversionError, match=expected_error):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")


def test_occlusion_level_from_shape_attribute_and_conflict_rules(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)

    # 单 shape 的 occlusion_level 属性可作为帧级等级来源
    natives = _write_baseline(study)
    native1 = natives[1]
    native1["flags"] = {}
    native1["shapes"][0]["attributes"] = {
        "visibility": "visible",
        "occluded_by": "none",
        "occlusion_level": "medium",
    }
    _write_frame(study, 1, native1)
    animation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    assert _frame_by_index(animation, 1)["occlusion_level"] == "medium"
    assert report["occlusion_level_counts"] == {"high": 1, "medium": 1, "none": 1}
    assert validate.validate_annotations(animation, study["metadata"]).ok

    # 多 shape 一致也可用；不一致报错
    native4 = natives[4]
    native4["flags"] = {}
    native4["shapes"][0]["attributes"]["occlusion_level"] = "low"
    native4["shapes"][1]["attributes"]["occlusion_level"] = "low"
    _write_frame(study, 4, native4)
    annotation2, _ = convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    assert _frame_by_index(annotation2, 4)["occlusion_level"] == "low"

    native4["shapes"][1]["attributes"]["occlusion_level"] = "high"
    _write_frame(study, 4, native4)
    with pytest.raises(convert.ConversionError, match="occlusion_level 不一致"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")

    # image flag 与 shape 属性冲突报错
    native4["shapes"][0]["attributes"]["occlusion_level"] = "low"
    native4["shapes"][1]["attributes"]["occlusion_level"] = "low"
    native4["flags"] = {"occlusion_high": True}
    _write_frame(study, 4, native4)
    with pytest.raises(convert.ConversionError, match="不一致"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")

    # 明确勾选 occlusion_unknown 时不报“未填写”，但仍进入待确认汇总
    native1["flags"] = {"occlusion_unknown": True}
    native1["shapes"][0]["attributes"].pop("occlusion_level")
    _write_frame(study, 1, native1)
    native4["flags"] = {"occlusion_high": True}
    delete_shape_attr = native4["shapes"][0]["attributes"].pop("occlusion_level")
    native4["shapes"][1]["attributes"].pop("occlusion_level")
    assert delete_shape_attr == "low"
    _write_frame(study, 4, native4)
    annotation3, report3 = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    assert _frame_by_index(annotation3, 1)["occlusion_level"] == "unknown"
    assert not any("occlusion_level 未填写" in warning for warning in report3["warnings"])
    assert any("仍有 1 帧 occlusion_level=unknown" in warning for warning in report3["warnings"])


# ---------------------------------------------------------------------------
# Description / Flags / difficult / 额外属性 -> notes
# ---------------------------------------------------------------------------
def test_notes_preserve_descriptions_flags_difficult_and_extra_attributes(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    native1["description"] = "frame note"
    native1["flags"] = {"occlusion_low": True, "night": True, "off": False}
    shape = native1["shapes"][0]
    shape["description"] = "  部分被挡  "
    shape["difficult"] = True
    shape["flags"] = {"blurry": True, "checked_no": False}
    shape["attributes"] = {
        "visibility": "partial",
        "occluded_by": "other",
        "age": "kitten",
        "weight_kg": 3.5,
    }
    _write_frame(study, 1, native1)

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame1 = _frame_by_index(annotation, 1)
    assert frame1["occlusion_level"] == "low"
    assert frame1["objects"][0]["visibility"] == "partial"
    assert frame1["objects"][0]["occluded_by"] == "other"
    assert frame1["notes"] == " ; ".join(
        [
            "[image] description: frame note",
            "[image] flags: night",
            "[shape#1 cat_01] description: 部分被挡",
            "[shape#1 cat_01] difficult=true",
            "[shape#1 cat_01] flags: blurry",
            "[shape#1 cat_01] attr age=kitten",
            "[shape#1 cat_01] attr weight_kg=3.5",
        ]
    )
    joined = "\n".join(report["warnings"])
    assert "未映射的 shape 属性 'age' 已保留到 notes" in joined
    assert "未映射的 shape 属性 'weight_kg' 已保留到 notes" in joined
    assert validate.validate_annotations(annotation, study["metadata"]).ok


# ---------------------------------------------------------------------------
# 非法原生字段：明确报错
# ---------------------------------------------------------------------------
def _append_second_shape(native: dict[str, Any]) -> None:
    native["shapes"].append(
        _shape(
            [[45, 5], [75, 5], [75, 50], [45, 50]],
            group_id=2,
            attributes={"visibility": "visible", "occluded_by": "none"},
        )
    )


@pytest.mark.parametrize(
    ("mutate", "expected_error"),
    [
        (lambda n: n["shapes"][0].update({"label": "dog"}), "仅支持 label='cat'"),
        (lambda n: n["shapes"][0].pop("label"), "仅支持 label='cat'"),
        (lambda n: n["shapes"][0].update({"shape_type": "polygon"}), "仅支持 shape_type='rectangle'"),
        (lambda n: n["shapes"][0].update({"points": [[5, 5], [40, 50]]}), "points 应为 4 个角点"),
        (lambda n: n["shapes"][0].update({"points": [[5, 5], [5, 5], [5, 5], [5, 5]]}), "退化为零宽/零高"),
        (lambda n: n["shapes"][0].update({"points": [[5, 5], [81, 5], [81, 50], [5, 50]]}), "超出图片边界"),
        (lambda n: n["shapes"][0].update({"points": [[5, 5], ["x", 5], [40, 50], [5, 50]]}), "有限数字"),
        (lambda n: n["shapes"][0].update({"points": [[-1, 5], [40, 5], [40, 50], [-1, 50]]}), "超出图片边界"),
        (lambda n: n["shapes"].__setitem__(0, "bad"), "应为对象"),
        (lambda n: n["shapes"][0].update({"review_status": "missed"}), "review_status"),
        (lambda n: n["shapes"][0].update({"attributes": "bad"}), "attributes 应为对象"),
        (lambda n: n["shapes"][0]["attributes"].update({"visibility": "occluded"}), "visibility"),
        (lambda n: n["shapes"][0]["attributes"].update({"visibility": 3}), "visibility 应为字符串"),
        (lambda n: n["shapes"][0]["attributes"].update({"occlusion_level": "partial"}), "occlusion_level"),
        (lambda n: n["shapes"][0].update({"description": ["x"]}), "description 应为字符串"),
        (lambda n: n["shapes"][0].update({"difficult": "yes"}), "difficult 应为布尔值"),
        (lambda n: n["shapes"][0].update({"flags": ["x"]}), "shape flags 应为对象"),
        (lambda n: n.update({"checked": "maybe"}), "checked 值不支持"),
        (lambda n: n.update({"imagePath": "other_frame.png"}), "imagePath"),
        (lambda n: n.update({"imageWidth": 81}), "imageWidth"),
        (lambda n: n.update({"imageWidth": True}), "imageWidth"),
        (lambda n: n.update({"imageHeight": 61}), "imageHeight"),
        (lambda n: n.update({"shapes": "bad"}), "shapes 应为列表"),
        (lambda n: n.update({"description": 123}), "顶层 description 应为字符串"),
        (lambda n: n.update({"flags": ["bad"]}), "顶层 flags 应为对象"),
        (
            lambda n: n["flags"].update({"occlusion_low": True}),
            "多个遮挡等级",
        ),
    ],
)
def test_invalid_native_fields_rejected_with_clear_errors(tmp_path: Path, mutate: Any, expected_error: str) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    mutate(native1)
    _write_frame(study, 1, native1)
    with pytest.raises(convert.ConversionError) as excinfo:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    assert expected_error in str(excinfo.value)


def test_duplicate_known_object_ids_in_one_frame_rejected(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    _append_second_shape(native1)
    native1["shapes"][1]["group_id"] = 1
    native1["shapes"][1]["attributes"] = {"visibility": "visible", "occluded_by": "none"}
    _write_frame(study, 1, native1)
    with pytest.raises(convert.ConversionError, match="同一帧内重复"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")


# ---------------------------------------------------------------------------
# 根节点 / 元数据 / JSON 解析 / 未匹配文件
# ---------------------------------------------------------------------------
def test_invalid_root_metadata_and_json_errors(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)

    with pytest.raises(convert.ConversionError, match="原生标注目录不存在"):
        convert.convert_native_annotations(tmp_path / "missing_dir", study["metadata_path"], annotator="tester")
    with pytest.raises(convert.ConversionError, match="元数据文件不存在"):
        convert.convert_native_annotations(study["native_dir"], tmp_path / "missing_meta.json", annotator="tester")

    bad_meta = tmp_path / "bad_meta.json"
    bad_meta.write_text("{not json", encoding="utf-8")
    with pytest.raises(convert.ConversionError, match="元数据 JSON 解析失败"):
        convert.convert_native_annotations(study["native_dir"], bad_meta, annotator="tester")

    metadata = study["metadata"]
    wrong_schema = copy.deepcopy(metadata)
    wrong_schema["schema_version"] = "2.0"
    wrong_schema_path = tmp_path / "wrong_schema.json"
    wrong_schema_path.write_text(json.dumps(wrong_schema), encoding="utf-8")
    with pytest.raises(convert.ConversionError, match="元数据格式不支持"):
        convert.convert_native_annotations(study["native_dir"], wrong_schema_path, annotator="tester")

    empty_frames = copy.deepcopy(metadata)
    empty_frames["frames"] = []
    empty_frames_path = tmp_path / "empty_frames.json"
    empty_frames_path.write_text(json.dumps(empty_frames), encoding="utf-8")
    with pytest.raises(convert.ConversionError, match="frames 缺失或为空"):
        convert.convert_native_annotations(study["native_dir"], empty_frames_path, annotator="tester")

    missing_key = copy.deepcopy(metadata)
    missing_key["frames"][1].pop("filename")
    missing_key_path = tmp_path / "missing_key.json"
    missing_key_path.write_text(json.dumps(missing_key), encoding="utf-8")
    with pytest.raises(convert.ConversionError, match="缺少 frame_index/timestamp_ms/filename"):
        convert.convert_native_annotations(study["native_dir"], missing_key_path, annotator="tester")

    # 原生 JSON 根节点不是对象 / JSON 损坏 / 图片缺失
    _write_baseline(study)
    frame1_path = study["native_dir"] / "demo_cats_frame_000001.json"
    frame1_path.write_text("[]", encoding="utf-8")
    with pytest.raises(convert.ConversionError, match="根节点应为对象"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    frame1_path.write_text("{broken", encoding="utf-8")
    with pytest.raises(convert.ConversionError, match="原生标注 JSON 解析失败"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")

    _write_baseline(study)
    image4 = Path(study["metadata"]["extraction"]["output_dir"]) / _frame_meta(study, 4)["filename"]
    image4.unlink()
    with pytest.raises(convert.ConversionError, match="图片文件不存在"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")


def test_unmatched_native_json_is_ignored_with_warning(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    extra_path = study["native_dir"] / "unknown_frame_999999.json"
    extra_path.write_text("{}", encoding="utf-8")

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    assert len(annotation["frames"]) == 3
    assert report["native_frames_converted"] == 3
    assert any("未匹配元数据候选帧" in warning and "unknown_frame_999999" in warning for warning in report["warnings"])


# ---------------------------------------------------------------------------
# 随仓库提供的 X-AnyLabeling 配置辅助文件
# ---------------------------------------------------------------------------
def test_config_helper_files_match_converter() -> None:
    attrs = json.loads((AI_SERVICE_ROOT / "configs" / "xanylabeling_b1_attributes.json").read_text(encoding="utf-8"))
    assert set(attrs) == {"cat", "__widget_types__"}
    assert attrs["__widget_types__"]["cat"] == {"visibility": "combobox", "occluded_by": "combobox"}

    visibility = attrs["cat"]["visibility"]
    assert visibility[0] == "unknown", "首个选项会被 X-AnyLabeling 用作未选择时的默认值，必须是 unknown"
    assert set(visibility) == set(validate.ALLOWED_VISIBILITY)

    occluded_by = attrs["cat"]["occluded_by"]
    assert occluded_by[0] == "unknown", "首个选项会被 X-AnyLabeling 用作未选择时的默认值，必须是 unknown"
    assert set(occluded_by) == {"unknown", "none", "other"} | {f"cat_{index:02d}" for index in range(1, 9)}
    for option in occluded_by:
        parsed = convert._parse_occluded_by(
            option, object_id="cat_09", self_group_id=9, where="config-test", warnings=[]
        )
        expected = None if option == "none" else option
        assert parsed == expected

    flags_text = (AI_SERVICE_ROOT / "configs" / "xanylabeling_b1_image_flags.txt").read_text(encoding="utf-8")
    flag_lines = flags_text.splitlines()
    assert flag_lines == [
        "occlusion_none",
        "occlusion_low",
        "occlusion_medium",
        "occlusion_high",
        "occlusion_unknown",
    ]
    assert {convert._occlusion_from_flag_name(line) for line in flag_lines} == set(validate.ALLOWED_OCCLUSION_LEVELS)

    for variant in (
        "occlusion_high",
        "occlusion_level:high",
        "occlusion_level=high",
        "occlusion_level_high",
    ):
        assert convert._occlusion_from_flag_name(variant) == "high"
    assert convert._occlusion_from_flag_name("night") is None


# ---------------------------------------------------------------------------
# Stage B1.1 GUI 兼容性修复：X-AnyLabeling v4.3.5 Label Flags
# ---------------------------------------------------------------------------
EXPECTED_LABEL_FLAGS = [
    "visibility_visible",
    "visibility_partial",
    "visibility_heavy",
    "visibility_unknown",
    "occluded_by_none",
    "occluded_by_cat_01",
    "occluded_by_cat_02",
    "occluded_by_cat_03",
    "occluded_by_cat_04",
    "occluded_by_cat_05",
    "occluded_by_cat_06",
    "occluded_by_cat_07",
    "occluded_by_cat_08",
    "occluded_by_other",
    "occluded_by_unknown",
]


def _shape_flags(*selected: str) -> dict[str, bool]:
    """模拟 X-AnyLabeling 保存的 shape.flags：配置中的 15 个键全部为 bool，仅勾选项为 true。"""
    flags = {name: False for name in EXPECTED_LABEL_FLAGS}
    for name in selected:
        assert name in flags, f"未知测试 flag: {name}"
        flags[name] = True
    return flags


def _write_two_cat_flags_frame(
    study: dict[str, Any],
    *,
    object_attributes: dict[str, Any],
    object_flags: dict[str, bool],
) -> None:
    native4 = _native(
        _frame_meta(study, 4)["filename"],
        study["metadata"]["width"],
        study["metadata"]["height"],
        [
            _shape(
                [[5, 5], [40, 5], [40, 50], [5, 50]],
                group_id=1,
                attributes=object_attributes,
                flags=object_flags,
            ),
            _shape(
                [[45, 5], [75, 5], [75, 50], [45, 50]],
                group_id=2,
                attributes={},
                flags=_shape_flags("visibility_visible", "occluded_by_none"),
            ),
        ],
        flags={"occlusion_high": True},
        checked=True,
    )
    _write_frame(study, 4, native4)


def test_label_flags_config_file_format_and_matching() -> None:
    path = AI_SERVICE_ROOT / "configs" / "xanylabeling_b1_label_flags.yaml"
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    assert list(loaded.keys()) == ["cat"]
    flags = loaded["cat"]
    assert isinstance(flags, list)
    assert flags == EXPECTED_LABEL_FLAGS
    assert len(set(flags)) == len(flags) == 15
    assert set(flags) == convert.LABEL_FLAG_KEYS

    # v4.3.5 label_dialog.py 使用 re.match(pattern, label) 匹配 label flags
    matched_for_cat = [pattern for pattern in loaded if re.match(pattern, "cat")]
    matched_for_dog = [pattern for pattern in loaded if re.match(pattern, "dog")]
    assert matched_for_cat == ["cat"]
    assert matched_for_dog == []


@pytest.mark.parametrize(
    ("flag_name", "expected"),
    [
        ("visibility_visible", "visible"),
        ("visibility_partial", "partial"),
        ("visibility_heavy", "heavy"),
        ("visibility_unknown", "unknown"),
    ],
)
def test_visibility_label_flags_map(tmp_path: Path, flag_name: str, expected: str) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    shape = native1["shapes"][0]
    shape["attributes"] = {}
    shape["flags"] = _shape_flags(flag_name)
    _write_frame(study, 1, native1)

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame1 = _frame_by_index(annotation, 1)
    assert frame1["objects"][0]["visibility"] == expected
    # 未勾选 occluded_by 组 -> 保持 unknown 并提示（不猜测）
    assert frame1["objects"][0]["occluded_by"] == "unknown"
    joined = "\n".join(report["warnings"])
    assert "visibility 未填写" not in joined
    assert "occluded_by 未填写，置为 unknown（待人工补充" in joined
    assert validate.validate_annotations(annotation, study["metadata"]).ok


@pytest.mark.parametrize(
    ("flag_name", "expected"),
    [
        ("occluded_by_none", None),
        ("occluded_by_cat_01", "cat_01"),
        ("occluded_by_cat_02", "cat_02"),
        ("occluded_by_cat_03", "cat_03"),
        ("occluded_by_cat_04", "cat_04"),
        ("occluded_by_cat_05", "cat_05"),
        ("occluded_by_cat_06", "cat_06"),
        ("occluded_by_cat_07", "cat_07"),
        ("occluded_by_cat_08", "cat_08"),
        ("occluded_by_other", "other"),
        ("occluded_by_unknown", "unknown"),
    ],
)
def test_occluded_by_label_flags_map(tmp_path: Path, flag_name: str, expected: str | None) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    target_id = int(expected.split("_")[1]) if isinstance(expected, str) and expected.startswith("cat_") else None
    if target_id is not None:
        object_gid = 9 if target_id == 1 else 1
        shapes = [
            _shape(
                [[5, 5], [40, 5], [40, 50], [5, 50]],
                group_id=object_gid,
                attributes={},
                flags=_shape_flags("visibility_visible", flag_name),
            ),
            _shape(
                [[45, 5], [75, 5], [75, 50], [45, 50]],
                group_id=target_id,
                attributes={},
                flags=_shape_flags("visibility_visible", "occluded_by_none"),
            ),
        ]
    else:
        shapes = [
            _shape(
                [[5, 5], [40, 5], [40, 50], [5, 50]],
                group_id=1,
                attributes={},
                flags=_shape_flags("visibility_visible", flag_name),
            )
        ]
    native4 = _native(
        _frame_meta(study, 4)["filename"],
        study["metadata"]["width"],
        study["metadata"]["height"],
        shapes,
        flags={"occlusion_high": True},
        checked=True,
    )
    _write_frame(study, 4, native4)

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame4 = _frame_by_index(annotation, 4)
    assert frame4["objects"][0]["visibility"] == "visible"
    assert frame4["objects"][0]["occluded_by"] == expected
    joined = "\n".join(report["warnings"])
    assert "occluded_by 未填写" not in joined
    assert "visibility 未填写" not in joined
    if expected == "unknown":
        assert "存在 occluded_by=unknown 的对象" in joined
    assert validate.validate_annotations(annotation, study["metadata"]).ok


def test_label_flags_all_unchecked_stays_unknown_with_warnings(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    native1["shapes"][0]["attributes"] = {}
    native1["shapes"][0]["flags"] = _shape_flags()
    _write_frame(study, 1, native1)

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame1 = _frame_by_index(annotation, 1)
    assert frame1["objects"][0]["visibility"] == "unknown"
    assert frame1["objects"][0]["occluded_by"] == "unknown"
    joined = "\n".join(report["warnings"])
    assert "visibility 未填写，置为 unknown（待人工补充；使用 Label Flags 时请勾选一项）" in joined
    assert "occluded_by 未填写，置为 unknown（待人工补充；使用 Label Flags 时请勾选一项）" in joined
    assert "存在 visibility=unknown 的对象" in joined
    assert "存在 occluded_by=unknown 的对象" in joined
    assert validate.validate_annotations(annotation, study["metadata"]).ok


@pytest.mark.parametrize(
    "selected",
    [
        ("visibility_visible", "visibility_partial"),
        ("visibility_heavy", "visibility_unknown"),
        (
            "visibility_visible",
            "visibility_partial",
            "visibility_heavy",
            "visibility_unknown",
        ),
    ],
)
def test_multiple_visibility_flags_rejected(tmp_path: Path, selected: tuple[str, ...]) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    native1["shapes"][0]["attributes"] = {}
    native1["shapes"][0]["flags"] = _shape_flags(*selected)
    _write_frame(study, 1, native1)

    with pytest.raises(convert.ConversionError) as excinfo:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    message = str(excinfo.value)
    assert "同时勾选了多个选项" in message
    assert "visibility" in message
    for name in selected:
        assert name in message


@pytest.mark.parametrize(
    "selected",
    [
        ("occluded_by_none", "occluded_by_other"),
        ("occluded_by_none", "occluded_by_unknown"),
        ("occluded_by_none", "occluded_by_cat_02"),
        ("occluded_by_unknown", "occluded_by_cat_02"),
        ("occluded_by_unknown", "occluded_by_other"),
        ("occluded_by_none", "occluded_by_cat_02", "occluded_by_other"),
        ("occluded_by_unknown", "occluded_by_cat_02", "occluded_by_other"),
    ],
)
def test_terminal_occluded_by_flags_conflict_rejected(tmp_path: Path, selected: tuple[str, ...]) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    native1["shapes"][0]["attributes"] = {}
    native1["shapes"][0]["flags"] = _shape_flags(*selected)
    _write_frame(study, 1, native1)

    with pytest.raises(convert.ConversionError) as excinfo:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    message = str(excinfo.value)
    assert "occluded_by 冲突" in message
    assert "none 与 unknown 不能同时选择" in message or "none/unknown 不能与其它遮挡来源同时选择" in message
    for name in selected:
        assert name in message


@pytest.mark.parametrize(
    ("attribute", "flag_names", "expected_error"),
    [
        ({"visibility": "visible"}, ("visibility_partial",), "visibility 冲突"),
        ({"visibility": "unknown"}, ("visibility_visible",), "visibility 冲突"),
        ({"occluded_by": "none"}, ("occluded_by_other",), "occluded_by 冲突"),
        ({"occluded_by": "cat_02"}, ("occluded_by_none",), "occluded_by 冲突"),
        ({"occluded_by": 2}, ("occluded_by_cat_03",), "occluded_by 冲突"),
    ],
)
def test_attributes_and_label_flags_conflict_rejected(
    tmp_path: Path,
    attribute: dict[str, Any],
    flag_names: tuple[str, ...],
    expected_error: str,
) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    selected = list(flag_names)
    if expected_error.startswith("visibility"):
        # 保证 occluded_by 不因未选而干扰错误结果；冲突在 visibility 上
        selected.append("occluded_by_none")
    else:
        # 保证 visibility 有值，突出 occluded_by 冲突
        selected.append("visibility_visible")
    _write_two_cat_flags_frame(study, object_attributes=attribute, object_flags=_shape_flags(*selected))

    with pytest.raises(convert.ConversionError) as excinfo:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    message = str(excinfo.value)
    assert expected_error in message
    assert "不一致" in message


@pytest.mark.parametrize(
    ("attribute", "flag_names", "expected_visibility", "expected_occluded_by"),
    [
        (
            {"visibility": "partial", "occluded_by": "none"},
            ("visibility_partial", "occluded_by_none"),
            "partial",
            None,
        ),
        (
            {"visibility": "visible", "occluded_by": "2"},
            ("visibility_visible", "occluded_by_cat_02"),
            "visible",
            "cat_02",
        ),
        (
            {"occluded_by": 2},
            ("visibility_visible", "occluded_by_cat_02"),
            "visible",
            "cat_02",
        ),
        (
            {"visibility": "unknown", "occluded_by": "unknown"},
            ("visibility_unknown", "occluded_by_unknown"),
            "unknown",
            "unknown",
        ),
    ],
)
def test_attributes_and_label_flags_agree_accepted(
    tmp_path: Path,
    attribute: dict[str, Any],
    flag_names: tuple[str, ...],
    expected_visibility: str,
    expected_occluded_by: str | None,
) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    _write_two_cat_flags_frame(study, object_attributes=attribute, object_flags=_shape_flags(*flag_names))

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame4 = _frame_by_index(annotation, 4)
    assert frame4["objects"][0]["visibility"] == expected_visibility
    assert frame4["objects"][0]["occluded_by"] == expected_occluded_by
    joined = "\n".join(report["warnings"])
    assert "冲突" not in joined
    assert "未填写" not in joined
    assert validate.validate_annotations(annotation, study["metadata"]).ok


def test_extra_shape_flags_stay_in_notes_without_duplicating_mapped_flags(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    flags = _shape_flags("visibility_partial", "occluded_by_cat_02")
    flags["blurry"] = True
    flags["ignored_flag"] = False
    _write_two_cat_flags_frame(study, object_attributes={}, object_flags=flags)

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame4 = _frame_by_index(annotation, 4)
    assert frame4["objects"][0]["visibility"] == "partial"
    assert frame4["objects"][0]["occluded_by"] == "cat_02"
    assert frame4["notes"] == "[shape#1 cat_01] flags: blurry"
    assert "visibility_partial" not in frame4["notes"]
    assert "occluded_by_cat_02" not in frame4["notes"]
    assert report["warnings"] == []
    assert validate.validate_annotations(annotation, study["metadata"]).ok


def test_label_flags_self_and_dangling_occluder_rejected(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    natives = _write_baseline(study)
    native1 = natives[1]
    native1["shapes"][0]["attributes"] = {}
    native1["shapes"][0]["flags"] = _shape_flags("visibility_visible", "occluded_by_cat_01")
    _write_frame(study, 1, native1)
    with pytest.raises(convert.ConversionError, match="不能指向自身") as excinfo:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    assert "shape.flags.occluded_by_cat_01" in str(excinfo.value)

    native1["shapes"][0]["flags"] = _shape_flags("visibility_visible", "occluded_by_cat_02")
    _write_frame(study, 1, native1)
    with pytest.raises(convert.ConversionError, match="未在本帧其他已标注对象中出现"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")


def test_label_flags_only_end_to_end_with_cli_and_validator(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    study = _setup_study(tmp_path)
    width, height = study["metadata"]["width"], study["metadata"]["height"]
    natives = {
        1: _native(
            _frame_meta(study, 1)["filename"],
            width,
            height,
            [
                _shape(
                    [[5, 5], [40, 5], [40, 50], [5, 50]],
                    group_id=1,
                    attributes={},
                    flags=_shape_flags("visibility_visible", "occluded_by_none"),
                )
            ],
            flags={"occlusion_none": True},
            checked=True,
        ),
        4: _native(
            _frame_meta(study, 4)["filename"],
            width,
            height,
            [
                _shape(
                    [[5, 5], [40, 5], [40, 50], [5, 50]],
                    group_id=1,
                    attributes={},
                    flags=_shape_flags("visibility_partial", "occluded_by_cat_02"),
                ),
                _shape(
                    [[25, 10], [70, 10], [70, 55], [25, 55]],
                    group_id=2,
                    attributes={},
                    flags=_shape_flags("visibility_heavy", "occluded_by_none"),
                ),
            ],
            flags={"occlusion_high": True},
            checked=False,
        ),
        7: _native(
            _frame_meta(study, 7)["filename"],
            width,
            height,
            [],
            flags={"occlusion_none": True},
            checked="failed",
        ),
    }
    for frame_index, native in natives.items():
        _write_frame(study, frame_index, native)

    code = convert.main(
        [
            "--annotations-dir",
            str(study["native_dir"]),
            "--metadata",
            str(study["metadata_path"]),
            "--annotator",
            "flags-tester",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    payload = json.loads(captured.out)
    assert payload["warnings"] == []
    assert payload["validation_status"] == "annotated"
    output_path = Path(payload["output"])
    output = json.loads(output_path.read_text(encoding="utf-8"))
    frame1 = _frame_by_index(output, 1)
    assert frame1["objects"][0]["visibility"] == "visible"
    assert frame1["objects"][0]["occluded_by"] is None
    frame4 = _frame_by_index(output, 4)
    assert frame4["objects"][0]["visibility"] == "partial"
    assert frame4["objects"][0]["occluded_by"] == "cat_02"
    assert frame4["objects"][1]["visibility"] == "heavy"
    assert frame4["objects"][1]["occluded_by"] is None
    assert _frame_by_index(output, 7)["visible_cat_count"] == 0

    assert validate.main(["--annotations", str(output_path), "--json"]) == 0
    validated = json.loads(capsys.readouterr().out)
    assert validated["ok"] is True and validated["status"] == "annotated"


def test_existing_trial_native_box_format_remains_convertible(tmp_path: Path) -> None:
    """模拟用户当前已画好的黑猫试标框（shape.flags/attributes 为空、含 kie_linking），确保不被转换器破坏。"""
    study = _setup_study(tmp_path)
    frame1_meta = _frame_meta(study, 1)
    width, height = study["metadata"]["width"], study["metadata"]["height"]
    native = {
        "version": "4.3.5",
        "flags": {
            "occlusion_none": False,
            "occlusion_low": False,
            "occlusion_medium": False,
            "occlusion_high": False,
            "occlusion_unknown": False,
        },
        "checked": False,
        "shapes": [
            {
                "review_status": "pending",
                "label": "cat",
                "score": None,
                "points": [[5, 5], [40, 5], [40, 50], [5, 50]],
                "group_id": 1,
                "description": "",
                "difficult": False,
                "shape_type": "rectangle",
                "flags": {},
                "attributes": {},
                "kie_linking": [],
            }
        ],
        "imagePath": frame1_meta["filename"],
        "imageData": None,
        "imageHeight": height,
        "imageWidth": width,
    }
    _write_frame(study, 1, native)
    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester", allow_missing_native=True
    )
    frame1 = _frame_by_index(annotation, 1)
    assert frame1["objects"] == [
        {
            "object_id": "cat_01",
            "bbox": [5.0, 5.0, 40.0, 50.0],
            "visibility": "unknown",
            "occluded_by": "unknown",
        }
    ]
    assert frame1["occlusion_level"] == "unknown"
    assert frame1["review_status"] == "pending"
    assert report["blank_frames_preserved"] == 2
    assert report["validation_status"] == "in_progress"
    joined = "\n".join(report["warnings"])
    assert "visibility 未填写" in joined
    assert "occluded_by 未填写" in joined
    assert "occlusion_level 未填写" in joined
    assert validate.validate_annotations(annotation, study["metadata"]).ok


# ---------------------------------------------------------------------------
# Stage B1.2 多遮挡来源（occluded_by 兼容标量 + 多来源列表）
# ---------------------------------------------------------------------------
def _rect_points(x1: float, y1: float, x2: float, y2: float) -> list[list[float]]:
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def _validator_object(
    object_id: str,
    occluded_by: Any,
    *,
    bbox: list[float] | None = None,
    visibility: str = "visible",
) -> dict[str, Any]:
    return {
        "object_id": object_id,
        "bbox": bbox if bbox is not None else [5, 5, 18, 18],
        "visibility": visibility,
        "occluded_by": occluded_by,
    }


def _annotation_for_validator(study: dict[str, Any], objects: list[dict[str, Any]]) -> dict[str, Any]:
    annotation = json.loads(study["template_path"].read_text(encoding="utf-8"))
    for frame in annotation["frames"]:
        frame["annotator"] = "tester"
        frame["review_status"] = "reviewed"
        frame["occlusion_level"] = "none"
        frame["notes"] = ""
        frame["objects"] = []
        frame["visible_cat_count"] = 0
    frame4 = _frame_by_index(annotation, 4)
    frame4["objects"] = objects
    frame4["visible_cat_count"] = len(objects)
    return annotation


@pytest.mark.parametrize(
    "occluded_by",
    [
        None,
        "cat_02",
        "other",
        "unknown",
        ["cat_02", "cat_03"],
        ["cat_02", "other"],
        ["other", "cat_02"],
        ["cat_02", "cat_03", "other"],
    ],
)
def test_validator_accepts_legacy_scalar_and_multi_source_list(tmp_path: Path, occluded_by: Any) -> None:
    study = _setup_study(tmp_path)
    objects = [
        _validator_object("cat_01", occluded_by, bbox=[2, 2, 18, 18], visibility="partial"),
        _validator_object("cat_02", None, bbox=[20, 2, 36, 18]),
        _validator_object("cat_03", None, bbox=[38, 2, 54, 18]),
    ]
    annotation = _annotation_for_validator(study, objects)
    result = validate.validate_annotations(annotation, study["metadata"])
    assert result.ok, result.errors


@pytest.mark.parametrize(
    ("occluded_by", "expected_error"),
    [
        ("cat_01", "不能指向自身"),
        (["cat_01", "cat_02"], "不能指向自身"),
        (["cat_02", "cat_02"], "遮挡来源重复"),
        (["cat_02", "other", "other"], "遮挡来源重复"),
        ([], "至少需要 2 个不同来源"),
        (["cat_02"], "至少需要 2 个不同来源"),
        (["unknown", "cat_02"], "不能与其他遮挡来源同时选择"),
        (["unknown", "other"], "不能与其他遮挡来源同时选择"),
        (["none", "cat_02"], "不能与其他来源同时选择"),
        ([None, "cat_02"], "必须为 'other' 或 cat_XX 字符串"),
        (["cat_1", "other"], "必须为 'other' 或 cat_XX"),
        (["cat_02", True], "必须为 'other' 或 cat_XX 字符串"),
        ("none", "occluded_by 必须为"),
        ("bush", "occluded_by 必须为"),
        (123, "occluded_by 必须为"),
        (True, "occluded_by 必须为"),
    ],
)
def test_validator_rejects_invalid_multi_source_occluded_by(
    tmp_path: Path, occluded_by: Any, expected_error: str
) -> None:
    study = _setup_study(tmp_path)
    objects = [
        _validator_object("cat_01", occluded_by, bbox=[2, 2, 18, 18], visibility="partial"),
        _validator_object("cat_02", None, bbox=[20, 2, 36, 18]),
        _validator_object("cat_03", None, bbox=[38, 2, 54, 18]),
    ]
    annotation = _annotation_for_validator(study, objects)
    result = validate.validate_annotations(annotation, study["metadata"])
    assert not result.ok
    assert expected_error in "\n".join(result.errors), result.errors


def test_converter_multi_source_label_flags_combinations(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    shapes = [
        _shape(
            _rect_points(2, 2, 18, 18),
            group_id=1,
            attributes={},
            flags=_shape_flags("visibility_visible", "occluded_by_none"),
        ),
        _shape(
            _rect_points(20, 2, 36, 18),
            group_id=2,
            attributes={},
            flags=_shape_flags("visibility_partial", "occluded_by_cat_01", "occluded_by_other"),
        ),
        _shape(
            _rect_points(38, 2, 54, 18),
            group_id=3,
            attributes={},
            flags=_shape_flags(
                "visibility_heavy",
                "occluded_by_cat_01",
                "occluded_by_cat_02",
                "occluded_by_other",
            ),
        ),
        _shape(
            _rect_points(56, 2, 72, 18),
            group_id=4,
            attributes={},
            flags=_shape_flags("visibility_partial", "occluded_by_cat_02", "occluded_by_cat_03"),
        ),
    ]
    _write_frame(
        study,
        4,
        _native(
            _frame_meta(study, 4)["filename"],
            study["metadata"]["width"],
            study["metadata"]["height"],
            shapes,
            flags={"occlusion_high": True},
            checked=True,
        ),
    )

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame4 = _frame_by_index(annotation, 4)
    assert [obj["object_id"] for obj in frame4["objects"]] == ["cat_01", "cat_02", "cat_03", "cat_04"]
    assert [obj["visibility"] for obj in frame4["objects"]] == ["visible", "partial", "heavy", "partial"]
    assert [obj["occluded_by"] for obj in frame4["objects"]] == [
        None,
        ["cat_01", "other"],
        ["cat_01", "cat_02", "other"],
        ["cat_02", "cat_03"],
    ]
    assert frame4["visible_cat_count"] == 4
    assert report["warnings"] == []
    result = validate.validate_annotations(annotation, study["metadata"])
    assert result.ok, result.errors


def test_multi_source_flags_partial_dict_and_order_normalized(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    # 模拟只保存被勾选键且顺序与 yaml 不同；转换应规范排序为 cats 升序、other 最后
    target_flags = {
        "occluded_by_other": True,
        "visibility_partial": True,
        "occluded_by_cat_02": True,
        "occluded_by_cat_01": True,
    }
    shapes = [
        _shape(
            _rect_points(2, 2, 18, 18),
            group_id=1,
            attributes={},
            flags=_shape_flags("visibility_visible", "occluded_by_none"),
        ),
        _shape(
            _rect_points(20, 2, 36, 18),
            group_id=2,
            attributes={},
            flags=_shape_flags("visibility_visible", "occluded_by_none"),
        ),
        _shape(_rect_points(38, 2, 54, 18), group_id=3, attributes={}, flags=target_flags),
    ]
    _write_frame(
        study,
        4,
        _native(
            _frame_meta(study, 4)["filename"],
            study["metadata"]["width"],
            study["metadata"]["height"],
            shapes,
            flags={"occlusion_high": True},
            checked=True,
        ),
    )

    annotation, _ = convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    frame4 = _frame_by_index(annotation, 4)
    assert frame4["objects"][2]["occluded_by"] == ["cat_01", "cat_02", "other"]
    assert validate.validate_annotations(annotation, study["metadata"]).ok


@pytest.mark.parametrize(
    ("attribute", "flag_selection"),
    [
        ({"visibility": "partial", "occluded_by": ["other", "cat_02"]}, None),
        (
            {"visibility": "partial", "occluded_by": ["other", "cat_02"]},
            ("visibility_partial", "occluded_by_cat_02", "occluded_by_other"),
        ),
        (
            {"occluded_by": ["cat_02", "other"]},
            ("visibility_partial", "occluded_by_other", "occluded_by_cat_02"),
        ),
    ],
)
def test_multi_source_attributes_list_and_flags_agreement(
    tmp_path: Path, attribute: dict[str, Any], flag_selection: tuple[str, ...] | None
) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    object_flags = _shape_flags(*flag_selection) if flag_selection is not None else {}
    shapes = [
        _shape(_rect_points(2, 2, 18, 18), group_id=1, attributes=attribute, flags=object_flags),
        _shape(
            _rect_points(20, 2, 36, 18),
            group_id=2,
            attributes={},
            flags=_shape_flags("visibility_visible", "occluded_by_none"),
        ),
    ]
    _write_frame(
        study,
        4,
        _native(
            _frame_meta(study, 4)["filename"],
            study["metadata"]["width"],
            study["metadata"]["height"],
            shapes,
            flags={"occlusion_high": True},
            checked=True,
        ),
    )

    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame4 = _frame_by_index(annotation, 4)
    assert frame4["objects"][0]["occluded_by"] == ["cat_02", "other"]
    assert frame4["objects"][0]["visibility"] == "partial"
    assert report["warnings"] == []
    assert validate.validate_annotations(annotation, study["metadata"]).ok


@pytest.mark.parametrize(
    "flag_selection",
    [
        ("visibility_partial", "occluded_by_cat_02"),
        ("visibility_partial", "occluded_by_cat_02", "occluded_by_other", "occluded_by_cat_03"),
    ],
)
def test_multi_source_attributes_vs_flags_conflict_not_merged(tmp_path: Path, flag_selection: tuple[str, ...]) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    shapes = [
        _shape(
            _rect_points(2, 2, 18, 18),
            group_id=1,
            attributes={"visibility": "partial", "occluded_by": ["other", "cat_02"]},
            flags=_shape_flags(*flag_selection),
        ),
        _shape(
            _rect_points(20, 2, 36, 18),
            group_id=2,
            attributes={},
            flags=_shape_flags("visibility_visible", "occluded_by_none"),
        ),
    ]
    _write_frame(
        study,
        4,
        _native(
            _frame_meta(study, 4)["filename"],
            study["metadata"]["width"],
            study["metadata"]["height"],
            shapes,
            flags={"occlusion_high": True},
            checked=True,
        ),
    )
    with pytest.raises(convert.ConversionError) as excinfo:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    message = str(excinfo.value)
    assert "occluded_by 冲突" in message
    assert "不一致" in message


def test_multi_source_self_reference_is_rejected_never_dropped(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    # flags: cat_01 多来源中混入自身 cat_01，必须报错而不是静默删掉自己
    shapes = [
        _shape(
            _rect_points(2, 2, 18, 18),
            group_id=1,
            attributes={},
            flags=_shape_flags("visibility_partial", "occluded_by_cat_01", "occluded_by_cat_02"),
        ),
        _shape(
            _rect_points(20, 2, 36, 18),
            group_id=2,
            attributes={},
            flags=_shape_flags("visibility_visible", "occluded_by_none"),
        ),
    ]
    _write_frame(
        study,
        4,
        _native(
            _frame_meta(study, 4)["filename"],
            study["metadata"]["width"],
            study["metadata"]["height"],
            shapes,
            flags={"occlusion_high": True},
            checked=True,
        ),
    )
    with pytest.raises(convert.ConversionError, match="不能指向自身") as flag_exc:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    assert "shape.flags.occluded_by_cat_01" in str(flag_exc.value)

    # attributes 列表中的自身引用同样报错
    native4 = _native(
        _frame_meta(study, 4)["filename"],
        study["metadata"]["width"],
        study["metadata"]["height"],
        [
            _shape(
                _rect_points(2, 2, 18, 18),
                group_id=1,
                attributes={"visibility": "partial", "occluded_by": ["cat_02", "cat_01"]},
                flags={},
            ),
            _shape(
                _rect_points(20, 2, 36, 18),
                group_id=2,
                attributes={},
                flags=_shape_flags("visibility_visible", "occluded_by_none"),
            ),
        ],
        flags={"occlusion_high": True},
        checked=True,
    )
    _write_frame(study, 4, native4)
    with pytest.raises(convert.ConversionError, match="不能指向自身") as attr_exc:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    assert "occluded_by[1]" in str(attr_exc.value)


def test_multi_source_dangling_target_rejected(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    shapes = [
        _shape(
            _rect_points(2, 2, 18, 18),
            group_id=1,
            attributes={},
            flags=_shape_flags("visibility_visible", "occluded_by_none"),
        ),
        _shape(
            _rect_points(20, 2, 36, 18),
            group_id=3,
            attributes={},
            flags=_shape_flags("visibility_partial", "occluded_by_cat_01", "occluded_by_cat_02"),
        ),
    ]
    _write_frame(
        study,
        4,
        _native(
            _frame_meta(study, 4)["filename"],
            study["metadata"]["width"],
            study["metadata"]["height"],
            shapes,
            flags={"occlusion_high": True},
            checked=True,
        ),
    )
    with pytest.raises(convert.ConversionError) as excinfo:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    message = str(excinfo.value)
    assert "occluded_by 中的来源 'cat_02'" in message
    assert "未在本帧其他已标注对象中出现" in message

    # attributes 列表中的悬空目标同样报错
    shapes[1]["attributes"] = {"visibility": "partial", "occluded_by": ["cat_01", "cat_99"]}
    shapes[1]["flags"] = {}
    _write_frame(
        study,
        4,
        _native(
            _frame_meta(study, 4)["filename"],
            study["metadata"]["width"],
            study["metadata"]["height"],
            shapes,
            flags={"occlusion_high": True},
            checked=True,
        ),
    )
    with pytest.raises(convert.ConversionError, match="cat_99"):
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")


@pytest.mark.parametrize(
    ("occluded_by", "expected_error"),
    [
        (["cat_02", "unknown"], "unknown 不能与其它遮挡来源同时选择"),
        (["cat_02", "none"], "none/null 不能与其它遮挡来源同时选择"),
        (["cat_02", None], "null(none) 不能与其它遮挡来源同时选择"),
        (["cat_02", "cat_02"], "遮挡来源重复"),
        (["cat_02"], "至少需要 2 个"),
        (["cat_02", "cat_1"], "非法"),
        (["cat_02", True], "不能为布尔值"),
        (["cat_02", 2.5], "格式不支持"),
    ],
)
def test_invalid_multi_source_attributes_lists_rejected(tmp_path: Path, occluded_by: Any, expected_error: str) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    shapes = [
        _shape(
            _rect_points(2, 2, 18, 18),
            group_id=1,
            attributes={"visibility": "visible", "occluded_by": occluded_by},
            flags={},
        ),
        _shape(
            _rect_points(20, 2, 36, 18),
            group_id=2,
            attributes={"visibility": "visible", "occluded_by": "none"},
            flags={},
        ),
    ]
    _write_frame(
        study,
        4,
        _native(
            _frame_meta(study, 4)["filename"],
            study["metadata"]["width"],
            study["metadata"]["height"],
            shapes,
            flags={"occlusion_high": True},
            checked=True,
        ),
    )
    with pytest.raises(convert.ConversionError) as excinfo:
        convert.convert_native_annotations(study["native_dir"], study["metadata_path"], annotator="tester")
    assert expected_error in str(excinfo.value)


def test_legacy_scalar_occluded_by_still_converts_to_scalar(tmp_path: Path) -> None:
    study = _setup_study(tmp_path)
    _write_baseline(study)
    shapes = [
        _shape(
            _rect_points(2, 2, 18, 18),
            group_id=1,
            attributes={"visibility": "visible", "occluded_by": "none"},
            flags={},
        ),
        _shape(
            _rect_points(20, 2, 36, 18),
            group_id=2,
            attributes={"visibility": "partial", "occluded_by": "cat_01"},
            flags={},
        ),
        _shape(
            _rect_points(38, 2, 54, 18),
            group_id=3,
            attributes={"visibility": "partial", "occluded_by": "other"},
            flags={},
        ),
    ]
    _write_frame(
        study,
        4,
        _native(
            _frame_meta(study, 4)["filename"],
            study["metadata"]["width"],
            study["metadata"]["height"],
            shapes,
            flags={"occlusion_high": True},
            checked=True,
        ),
    )
    annotation, report = convert.convert_native_annotations(
        study["native_dir"], study["metadata_path"], annotator="tester"
    )
    frame4 = _frame_by_index(annotation, 4)
    assert [obj["occluded_by"] for obj in frame4["objects"]] == [None, "cat_01", "other"]
    assert all(not isinstance(obj["occluded_by"], list) for obj in frame4["objects"])
    assert report["warnings"] == []
    assert validate.validate_annotations(annotation, study["metadata"]).ok


def test_multi_source_flags_end_to_end_cli_and_validator(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    study = _setup_study(tmp_path)
    width, height = study["metadata"]["width"], study["metadata"]["height"]
    natives = {
        1: _native(
            _frame_meta(study, 1)["filename"],
            width,
            height,
            [
                _shape(
                    _rect_points(2, 2, 18, 18),
                    group_id=1,
                    attributes={},
                    flags=_shape_flags("visibility_visible", "occluded_by_none"),
                )
            ],
            flags={"occlusion_low": True},
            checked=True,
        ),
        4: _native(
            _frame_meta(study, 4)["filename"],
            width,
            height,
            [
                _shape(
                    _rect_points(2, 2, 18, 18),
                    group_id=1,
                    attributes={},
                    flags=_shape_flags("visibility_visible", "occluded_by_none"),
                ),
                _shape(
                    _rect_points(20, 2, 36, 18),
                    group_id=2,
                    attributes={},
                    flags=_shape_flags("visibility_partial", "occluded_by_cat_01", "occluded_by_other"),
                ),
                _shape(
                    _rect_points(38, 2, 54, 18),
                    group_id=3,
                    attributes={},
                    flags=_shape_flags(
                        "visibility_heavy",
                        "occluded_by_cat_01",
                        "occluded_by_cat_02",
                        "occluded_by_other",
                    ),
                ),
            ],
            flags={"occlusion_high": True},
            checked=False,
        ),
        7: _native(
            _frame_meta(study, 7)["filename"],
            width,
            height,
            [],
            flags={"occlusion_none": True},
            checked="failed",
        ),
    }
    for frame_index, native in natives.items():
        _write_frame(study, frame_index, native)
    natives_dir = study["native_dir"]
    # 记录原生文件哈希以确认转换不修改源文件
    native_hashes = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in natives_dir.glob("*.json")}
    template_hash = hashlib.sha256(study["template_path"].read_bytes()).hexdigest()

    code = convert.main(
        [
            "--annotations-dir",
            str(natives_dir),
            "--metadata",
            str(study["metadata_path"]),
            "--annotator",
            "multi-tester",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0, captured.err
    payload = json.loads(captured.out)
    assert payload["warnings"] == []
    assert payload["validation_status"] == "annotated"
    output_path = Path(payload["output"])
    output = json.loads(output_path.read_text(encoding="utf-8"))
    frame4 = _frame_by_index(output, 4)
    assert [obj["occluded_by"] for obj in frame4["objects"]] == [
        None,
        ["cat_01", "other"],
        ["cat_01", "cat_02", "other"],
    ]

    assert validate.main(["--annotations", str(output_path), "--json"]) == 0
    validated = json.loads(capsys.readouterr().out)
    assert validated["ok"] is True and validated["status"] == "annotated"
    assert hashlib.sha256(study["template_path"].read_bytes()).hexdigest() == template_hash
    for path in natives_dir.glob("*.json"):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == native_hashes[path.name]
