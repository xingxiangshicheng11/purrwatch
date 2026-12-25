"""Stage B1.7.1 测试：严格验收占位属性回归 + 授权 bbox 最小修复 + 独立备份合并。"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from scripts import convert_xanylabeling_annotations as convert
from scripts import eating_b17_1_final_acceptance as b171
from scripts import validate_occlusion_annotations as validate
from scripts.preannotate_occlusion_frames import IMAGE_FLAG_KEYS, LABEL_FLAG_KEYS


def _shape_flags(*selected: str) -> dict[str, bool]:
    flags = {key: False for key in LABEL_FLAG_KEYS}
    for key in selected:
        flags[key] = True
    return flags


def _top_flags(*selected: str) -> dict[str, bool]:
    flags = {key: False for key in IMAGE_FLAG_KEYS}
    for key in selected:
        flags[key] = True
    return flags


def _points(bbox: list[float]) -> list[list[float]]:
    x1, y1, x2, y2 = bbox
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def _shape(
    bbox: list[float],
    *,
    gid: int | None = 1,
    flags: dict[str, bool] | None = None,
) -> dict[str, Any]:
    return {
        "review_status": "pending",
        "label": "cat",
        "score": 0.9,
        "points": _points(bbox),
        "group_id": gid,
        "description": "",
        "difficult": False,
        "shape_type": "rectangle",
        "flags": flags if flags is not None else _shape_flags(),
        "attributes": {},
        "kie_linking": [],
    }


def _native(
    filename: str,
    shapes: list[dict[str, Any]],
    *,
    top_flags: dict[str, bool] | None = None,
    checked: Any = True,
    width: int = 2560,
    height: int = 1440,
) -> dict[str, Any]:
    return {
        "version": "4.3.5",
        "flags": top_flags if top_flags is not None else _top_flags("occlusion_medium"),
        "checked": checked,
        "shapes": shapes,
        "imagePath": filename,
        "imageData": None,
        "imageHeight": height,
        "imageWidth": width,
        "description": "",
    }


def _setup_convert(tmp_path: Path, native: dict[str, Any]) -> tuple[Path, Path, dict[str, Any]]:
    native_dir = tmp_path / "native"
    native_dir.mkdir()
    filename = "Multiple_cats_are_eating_frame_000001.png"
    (native_dir / "Multiple_cats_are_eating_frame_000001.json").write_text(
        json.dumps(native, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    frames = [
        {
            "frame_index": 1,
            "timestamp_ms": 0,
            "filename": filename,
            "width": 2560,
            "height": 1440,
        }
    ]
    metadata = {
        "schema_version": "1.0",
        "video": "test eating.mp4",
        "video_key": "eating",
        "fps": 29.97,
        "width": 2560,
        "height": 1440,
        "frames": frames,
    }
    metadata_path = tmp_path / "metadata.json"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    return native_dir, metadata_path, metadata


# ---------------------------------------------------------------------------
# 严格验收回归：checked=true 但字段未填写不得通过
# ---------------------------------------------------------------------------
def test_checked_true_with_missing_fields_records_placeholder_and_fails_strict_validation(tmp_path: Path) -> None:
    shape = _shape([0.0, 300.0, 1200.0, 1200.0], gid=1)  # visibility/occluded_by 未勾选
    native = _native("Multiple_cats_are_eating_frame_000001.png", [shape], checked=True)
    native_dir, metadata_path, metadata = _setup_convert(tmp_path, native)

    annotation, report = convert.convert_native_annotations(native_dir, metadata_path, annotator="tester")
    frame = annotation["frames"][0]
    assert frame["review_status"] == "reviewed"  # 历史转换行为：checked=true 仍映射为 reviewed
    assert frame["objects"][0]["visibility"] == "unknown"
    assert frame["objects"][0]["occluded_by"] == "unknown"
    assert annotation["unfilled_fields"] == [
        {"frame_index": 1, "shape_index": 0, "fields": ["visibility", "occluded_by"]}
    ]
    assert annotation["unfilled_frame_fields"] == []
    assert any("visibility 未填写" in warning for warning in report["warnings"])

    # 宽松校验保持兼容（非严格流程）
    assert validate.validate_annotations(annotation, metadata).ok

    # 严格验收必须识别出“未填写占位”而拒绝
    for kwargs in ({"require_complete": True}, {"require_reviewed": True}):
        strict = validate.validate_annotations(annotation, metadata, **kwargs)
        assert not strict.ok
        joined = "\n".join(strict.errors)
        assert "未填写的原生属性" in joined
        assert "frame_index=1.shapes[0](visibility,occluded_by)" in joined
        assert "不等同于人工明确填写" in joined
    both = validate.validate_annotations(annotation, metadata, require_complete=True, require_reviewed=True)
    assert not both.ok


def test_explicit_human_unknown_is_allowed_under_strict_validation(tmp_path: Path) -> None:
    shape = _shape(
        [0.0, 300.0, 1200.0, 1200.0],
        gid=1,
        flags=_shape_flags("visibility_unknown", "occluded_by_unknown"),
    )
    native = _native(
        "Multiple_cats_are_eating_frame_000001.png",
        [shape],
        top_flags=_top_flags("occlusion_unknown"),
        checked=True,
    )
    native_dir, metadata_path, metadata = _setup_convert(tmp_path, native)

    annotation, report = convert.convert_native_annotations(native_dir, metadata_path, annotator="tester")
    frame = annotation["frames"][0]
    assert frame["objects"][0]["visibility"] == "unknown"
    assert frame["objects"][0]["occluded_by"] == "unknown"
    assert frame["occlusion_level"] == "unknown"
    assert frame["review_status"] == "reviewed"
    assert annotation["unfilled_fields"] == []
    assert annotation["unfilled_frame_fields"] == []
    assert not any("未填写" in warning for warning in report["warnings"])
    strict = validate.validate_annotations(annotation, metadata, require_complete=True, require_reviewed=True)
    assert strict.ok, strict.errors


def test_missing_group_id_and_occlusion_level_fail_strict_validation(tmp_path: Path) -> None:
    shape = _shape(
        [0.0, 300.0, 1200.0, 1200.0],
        gid=None,
        flags=_shape_flags("visibility_visible", "occluded_by_none"),
    )
    native = _native(
        "Multiple_cats_are_eating_frame_000001.png",
        [shape],
        top_flags=_top_flags(),  # occlusion_level 未填写
        checked=True,
    )
    native_dir, metadata_path, metadata = _setup_convert(tmp_path, native)
    annotation, _report = convert.convert_native_annotations(native_dir, metadata_path, annotator="tester")
    assert annotation["unfilled_fields"] == [{"frame_index": 1, "shape_index": 0, "fields": ["group_id"]}]
    assert annotation["unfilled_frame_fields"] == [{"frame_index": 1, "fields": ["occlusion_level"]}]
    strict = validate.validate_annotations(annotation, metadata, require_complete=True, require_reviewed=True)
    assert not strict.ok
    joined = "\n".join(strict.errors)
    assert "frame_index=1.shapes[0](group_id)" in joined
    assert "frame_index=1(occlusion_level)" in joined


def test_multiple_visibility_flags_still_rejected_by_converter(tmp_path: Path) -> None:
    shape = _shape(
        [0.0, 300.0, 1200.0, 1200.0],
        gid=1,
        flags=_shape_flags("visibility_visible", "visibility_unknown", "occluded_by_none"),
    )
    native = _native("Multiple_cats_are_eating_frame_000001.png", [shape], checked=True)
    native_dir, metadata_path, _metadata = _setup_convert(tmp_path, native)
    with pytest.raises(convert.ConversionError, match="visibility 组同时勾选了多个选项"):
        convert.convert_native_annotations(native_dir, metadata_path, annotator="tester")


# ---------------------------------------------------------------------------
# 授权 bbox 最小修复与独立备份合并
# ---------------------------------------------------------------------------
def _native_with_oob(
    filename: str, *, shape1_gid: int = 2, x2: float = 2560.2307692307695, extra_note: str = ""
) -> dict[str, Any]:
    shapes = [
        _shape([0.0, 380.0, 1250.0, 1240.0], gid=1, flags=_shape_flags("visibility_visible", "occluded_by_none")),
        _shape(
            [1366.5730692307695, 441.7389, x2, 1163.6188],
            gid=shape1_gid,
            flags=_shape_flags("visibility_visible", "occluded_by_none"),
        ),
        _shape(
            [1019.4238, 366.3601, 1598.4021, 919.1028],
            gid=3,
            flags=_shape_flags("visibility_partial", "occluded_by_cat_01", "occluded_by_cat_02"),
        ),
    ]
    native = _native(filename, shapes, checked=True)
    native["description"] = extra_note
    return native


def test_apply_authorized_repair_only_changes_two_right_edge_x_coords() -> None:
    native = _native_with_oob("Multiple_cats_are_eating_frame_000149.png", extra_note="keep")
    original = copy.deepcopy(native)
    patched, record = b171.apply_authorized_repair(native, 149)
    assert record is not None
    assert record["changed_json_paths"] == [
        "shapes[1].points[1][0]",
        "shapes[1].points[2][0]",
    ]
    assert patched["shapes"][1]["points"][1][0] == 2560.0
    assert patched["shapes"][1]["points"][2][0] == 2560.0
    # 其余字段/坐标/属性不变
    assert patched["description"] == "keep"
    assert patched["shapes"][1]["group_id"] == 2
    assert patched["shapes"][1]["flags"] == native["shapes"][1]["flags"]
    assert patched["shapes"][0] == original["shapes"][0]
    assert patched["shapes"][2] == original["shapes"][2]
    for pi in (0, 3):
        assert patched["shapes"][1]["points"][pi] == original["shapes"][1]["points"][pi]

    # 授权之外的帧不存在修复动作
    other = _native_with_oob("Multiple_cats_are_eating_frame_000202.png")
    same, rec_none = b171.apply_authorized_repair(other, 202)
    assert rec_none is None and same == other

    # group_id 或原值不符时拒绝
    with pytest.raises(b171.AcceptanceError, match="group_id"):
        b171.apply_authorized_repair(_native_with_oob("x.png", shape1_gid=3), 149)
    with pytest.raises(b171.AcceptanceError, match="不一致"):
        b171.apply_authorized_repair(_native_with_oob("x.png", x2=2560.0), 149)


def test_prepare_b171_backs_up_repairs_only_authorized_and_keeps_sources(tmp_path: Path) -> None:
    frames = [149, 202, 203]
    source_dir = tmp_path / "source"
    b16_dir = tmp_path / "b16"
    source_dir.mkdir()
    b16_dir.mkdir()
    frames_meta = []
    payloads: dict[int, dict[str, Any]] = {
        149: _native_with_oob("Multiple_cats_are_eating_frame_000149.png", extra_note="source149"),
        202: _native_with_oob("Multiple_cats_are_eating_frame_000202.png", x2=2560.0, extra_note="source202"),
        203: _native_with_oob("Multiple_cats_are_eating_frame_000203.png", extra_note="source203"),
    }
    for fi in frames:
        stem = b171._frame_filename(fi)
        png_bytes = f"png-{fi}".encode()
        (source_dir / f"{stem}.png").write_bytes(png_bytes)
        (source_dir / f"{stem}.json").write_text(
            json.dumps(payloads[fi], ensure_ascii=False, indent=2), encoding="utf-8"
        )
        frames_meta.append(
            {
                "frame_index": fi,
                "filename": f"{stem}.png",
                "width": 2560,
                "height": 1440,
                "sha256": hashlib.sha256(png_bytes).hexdigest(),
            }
        )
    # 最新 2 帧（202/203）来自 b16：202 有普通改动，203 有越界
    payload202 = _native_with_oob("Multiple_cats_are_eating_frame_000202.png", x2=2560.0, extra_note="latest202")
    payload203 = _native_with_oob("Multiple_cats_are_eating_frame_000203.png", extra_note="latest203")
    for fi, payload in ((202, payload202), (203, payload203)):
        stem = b171._frame_filename(fi)
        (b16_dir / f"{stem}.png").write_bytes(f"png-{fi}".encode())
        (b16_dir / f"{stem}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    metadata_path = tmp_path / "metadata.json"
    metadata_path.write_text(
        json.dumps(
            {
                "schema_version": "1.0",
                "video": "test.mp4",
                "video_key": "eating",
                "fps": 29.97,
                "width": 2560,
                "height": 1440,
                "frames": frames_meta,
            }
        ),
        encoding="utf-8",
    )
    b16_manifest_path = tmp_path / "b16_manifest.json"
    b16_manifest_path.write_text(json.dumps({"target_frames": [202, 203]}), encoding="utf-8")
    backup_dir = tmp_path / "backup"
    output_dir = tmp_path / "out"

    backup_manifest, merge_manifest = b171.prepare_b171(
        source_dir=source_dir,
        b16_dir=b16_dir,
        metadata_path=metadata_path,
        b16_manifest_path=b16_manifest_path,
        backup_dir=backup_dir,
        output_dir=output_dir,
        expected_total=3,
    )
    assert backup_manifest["counts"] == {"original_26": 1, "updated_22": 2, "total": 3}
    assert merge_manifest["counts"]["repaired_frames"] == 2
    images_dir = output_dir / "images"
    assert len(list(images_dir.glob("*.json"))) == 3
    assert len(list(images_dir.glob("*.png"))) == 3
    # 修复仅发生在 149 与 203 的 shape1 右边界 x 坐标
    for fi in (149, 203):
        out = json.loads((images_dir / f"{b171._frame_filename(fi)}.json").read_text(encoding="utf-8"))
        assert out["shapes"][1]["points"][1][0] == 2560.0
        assert out["shapes"][1]["points"][2][0] == 2560.0
        assert out["shapes"][1]["group_id"] == 2
        origin_dir = b16_dir if fi == 203 else source_dir
        src = json.loads((origin_dir / f"{b171._frame_filename(fi)}.json").read_text(encoding="utf-8"))
        assert out["shapes"][1]["flags"] == src["shapes"][1]["flags"]
        assert out["description"] == src["description"]
    # 非授权帧输出字节与源（最新人工）一致；源文件本身未被修改（仍为越界原值）
    out202 = (images_dir / f"{b171._frame_filename(202)}.json").read_bytes()
    assert out202 == (b16_dir / f"{b171._frame_filename(202)}.json").read_bytes()
    src149 = json.loads((source_dir / f"{b171._frame_filename(149)}.json").read_text(encoding="utf-8"))
    assert src149["shapes"][1]["points"][1][0] == 2560.2307692307695
    src203 = json.loads((b16_dir / f"{b171._frame_filename(203)}.json").read_text(encoding="utf-8"))
    assert src203["shapes"][1]["points"][1][0] == 2560.2307692307695
    # 备份为修复前原样字节
    backup149 = backup_dir / "original_26" / f"{b171._frame_filename(149)}.json"
    backup203 = backup_dir / "updated_22" / f"{b171._frame_filename(203)}.json"
    assert backup149.read_bytes() == (source_dir / f"{b171._frame_filename(149)}.json").read_bytes()
    assert backup203.read_bytes() == (b16_dir / f"{b171._frame_filename(203)}.json").read_bytes()

    # 已存在输出目录拒绝覆盖
    with pytest.raises(b171.AcceptanceError, match="拒绝覆盖"):
        b171.prepare_b171(
            source_dir=source_dir,
            b16_dir=b16_dir,
            metadata_path=metadata_path,
            b16_manifest_path=b16_manifest_path,
            backup_dir=tmp_path / "backup2",
            output_dir=output_dir,
            expected_total=3,
        )
