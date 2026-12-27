"""Stage B1.7 测试：Eating 最新人工标注扫描/备份/合并/严格审计（合成数据，不触碰真实输出）。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from scripts import eating_b17_acceptance as acc
from scripts.preannotate_occlusion_frames import IMAGE_FLAG_KEYS, LABEL_FLAG_KEYS


def _flags(*selected: str) -> dict[str, bool]:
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
    gid: int | None = None,
    flags: dict[str, bool] | None = None,
    review_status: str = "pending",
) -> dict[str, Any]:
    return {
        "review_status": review_status,
        "label": "cat",
        "score": 0.9,
        "points": _points(bbox),
        "group_id": gid,
        "description": "",
        "difficult": False,
        "shape_type": "rectangle",
        "flags": flags if flags is not None else _flags(),
        "attributes": {},
        "kie_linking": [],
    }


def _frame(shapes: list[dict[str, Any]], *, image_flag: str = "medium", checked: Any = True) -> dict[str, Any]:
    return {
        "version": "4.3.5",
        "flags": _top_flags(f"occlusion_{image_flag}"),
        "checked": checked,
        "shapes": shapes,
        "imagePath": "frame.png",
        "imageData": None,
        "imageHeight": 1440,
        "imageWidth": 2560,
        "description": "",
    }


def _complete_frame() -> dict[str, Any]:
    return _frame(
        [
            _shape([0.0, 300.0, 1200.0, 1200.0], gid=1, flags=_flags("visibility_visible", "occluded_by_none")),
            _shape([1300.0, 300.0, 2400.0, 1200.0], gid=2, flags=_flags("visibility_visible", "occluded_by_none")),
            _shape(
                [1000.0, 250.0, 1700.0, 900.0],
                gid=3,
                flags=_flags("visibility_partial", "occluded_by_cat_01", "occluded_by_cat_02"),
            ),
        ]
    )


def test_audit_complete_reviewed_frame_and_multi_source_valid() -> None:
    audit = acc.audit_native_frame(1, _complete_frame())
    assert audit["state"] == "reviewed"
    assert audit["complete"] is True and audit["reviewed"] is True
    assert audit["issues"] == []
    assert audit["missing_fields"] == []
    assert audit["bbox_oob"] == []
    assert audit["shapes"][2]["occluded_by_multi_source"] is True
    assert sorted(audit["shapes"][2]["occluded_by_tokens"]) == ["cat_01", "cat_02"]
    agg = acc._aggregate_audits([audit], 1)
    assert agg["strict_acceptance_passed"] is True
    assert agg["total_objects"] == 3
    assert agg["attribute_distribution"]["occluded_by_multi_source_shapes"] == 1


def test_audit_missing_attrs_not_treated_as_confirmed_even_checked_true() -> None:
    frame = _frame(
        [
            _shape([0.0, 300.0, 1200.0, 1200.0], gid=1),  # vis/occ 缺失
            _shape([1300.0, 300.0, 2400.0, 1200.0], gid=None, flags=_flags("visibility_partial", "occluded_by_cat_01")),
        ]
    )
    audit = acc.audit_native_frame(202, frame)
    assert audit["checked"] is True
    assert audit["checked_true_but_incomplete"] is True
    assert audit["complete"] is False and audit["reviewed"] is False
    assert audit["state"] == "partial_human"
    kinds = [field["field"] for field in audit["missing_fields"]]
    assert sorted(kinds) == ["group_id", "occluded_by", "visibility"]
    assert {issue["kind"] for issue in audit["issues"]} >= {
        "missing_group_id",
        "missing_visibility",
        "missing_occluded_by",
    }
    agg = acc._aggregate_audits([audit], 1)
    assert agg["strict_acceptance_passed"] is False
    assert agg["checked_true_but_incomplete_frames"] == [202]


def test_audit_detects_bbox_oob_duplicate_self_dangling_and_illegal_multi() -> None:
    frame = _frame(
        [
            _shape(
                [0.0, 300.0, 2560.2307692307695, 1200.0],
                gid=1,
                flags=_flags("visibility_visible", "occluded_by_none", "occluded_by_cat_01"),
            ),
            _shape([1300.0, 300.0, 2400.0, 1200.0], gid=1, flags=_flags("visibility_visible", "occluded_by_cat_08")),
            _shape([1000.0, 250.0, 1700.0, 900.0], gid=3, flags=_flags("visibility_visible", "occluded_by_cat_03")),
        ]
    )
    audit = acc.audit_native_frame(149, frame)
    kinds = {issue["kind"] for issue in audit["issues"]}
    assert "bbox_out_of_bounds" in kinds
    assert "duplicate_group_id" in kinds
    assert "self_occluded_by" in kinds
    assert "dangling_occluded_by" in kinds
    assert "illegal_multi_occluded_by" in kinds
    assert audit["bbox_oob"][0]["frame_index"] == 149
    assert audit["bbox_oob"][0]["shape_index"] == 0
    assert audit["bbox_oob"][0]["excess_right"] == pytest.approx(0.2307692307695, abs=1e-9)
    agg = acc._aggregate_audits([audit], 1)
    assert agg["strict_acceptance_passed"] is False
    assert agg["hard_issue_count"] >= 5


def test_prepare_and_merge_backup_copy_and_no_overwrite(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    b16_dir = tmp_path / "b16"
    source_dir.mkdir()
    b16_dir.mkdir()
    frames_meta = []
    frame_data: dict[int, dict[str, Any]] = {
        1: _complete_frame(),
        2: _complete_frame(),
        3: _complete_frame(),
    }
    for fi in (1, 2, 3):
        stem = acc._frame_filename(fi)
        png_bytes = f"png-{fi}".encode()
        (source_dir / f"{stem}.png").write_bytes(png_bytes)
        (source_dir / f"{stem}.json").write_text(json.dumps(frame_data[fi]), encoding="utf-8")
        frames_meta.append(
            {
                "frame_index": fi,
                "filename": f"{stem}.png",
                "width": 2560,
                "height": 1440,
                "sha256": hashlib.sha256(png_bytes).hexdigest(),
            }
        )
    # 最新 22 帧中的 f2、f3 来自 b16 目录（模拟人工修改后的内容）
    updated2 = _complete_frame()
    updated2["description"] = "latest-human-edit"
    for fi, payload in ((2, updated2), (3, frame_data[3])):
        stem = acc._frame_filename(fi)
        (b16_dir / f"{stem}.png").write_bytes(f"png-{fi}".encode())
        (b16_dir / f"{stem}.json").write_text(json.dumps(payload), encoding="utf-8")
    metadata_path = tmp_path / "metadata.json"
    metadata_path.write_text(
        json.dumps({"video": "test.mp4", "video_key": "eating", "width": 2560, "height": 1440, "frames": frames_meta}),
        encoding="utf-8",
    )
    b16_manifest_path = tmp_path / "b16_manifest.json"
    b16_manifest_path.write_text(json.dumps({"target_frames": [2, 3]}), encoding="utf-8")
    backup_dir = tmp_path / "backup"
    output_dir = tmp_path / "out"

    backup_manifest, merge_manifest = acc.prepare_and_merge(
        source_dir=source_dir,
        b16_dir=b16_dir,
        metadata_path=metadata_path,
        b16_manifest_path=b16_manifest_path,
        backup_dir=backup_dir,
        output_dir=output_dir,
        expected_total=3,
    )
    assert backup_manifest["counts"] == {"original_26": 1, "updated_22": 2, "total": 3}
    assert merge_manifest["counts"]["frames_total"] == 3
    assert merge_manifest["counts"]["from_preannotation_batch"] == 1
    assert merge_manifest["counts"]["from_propagation_eating_b16"] == 2
    images_dir = output_dir / "images"
    assert len(list(images_dir.glob("*.json"))) == 3
    assert len(list(images_dir.glob("*.png"))) == 3
    assert {p.stem for p in images_dir.glob("*.json")} == {p.stem for p in images_dir.glob("*.png")}
    out2 = json.loads((images_dir / f"{acc._frame_filename(2)}.json").read_text(encoding="utf-8"))
    assert out2["description"] == "latest-human-edit"
    assert (images_dir / f"{acc._frame_filename(2)}.json").read_bytes() == (
        b16_dir / f"{acc._frame_filename(2)}.json"
    ).read_bytes()
    assert (images_dir / f"{acc._frame_filename(1)}.json").read_bytes() == (
        source_dir / f"{acc._frame_filename(1)}.json"
    ).read_bytes()
    # 备份 JSON 与源字节一致
    for entry in backup_manifest["entries"]:
        assert Path(entry["backup_json"]).read_bytes() == Path(entry["source_json"]).read_bytes()

    # 已存在输出目录时拒绝覆盖
    with pytest.raises(acc.AcceptanceError, match="拒绝覆盖"):
        acc.prepare_and_merge(
            source_dir=source_dir,
            b16_dir=b16_dir,
            metadata_path=metadata_path,
            b16_manifest_path=b16_manifest_path,
            backup_dir=tmp_path / "backup2",
            output_dir=output_dir,
            expected_total=3,
        )


def test_cross_frame_hints_detect_large_shift_and_missing_gid() -> None:
    frame_a = _frame(
        [
            _shape([0.0, 300.0, 1200.0, 1200.0], gid=1, flags=_flags("visibility_visible", "occluded_by_none")),
            _shape([1000.0, 300.0, 1400.0, 900.0], gid=3, flags=_flags("visibility_visible", "occluded_by_none")),
        ]
    )
    frame_b = _frame(
        [
            _shape([0.0, 300.0, 1200.0, 1200.0], gid=1, flags=_flags("visibility_visible", "occluded_by_none")),
            _shape([1500.0, 300.0, 1900.0, 900.0], gid=3, flags=_flags("visibility_visible", "occluded_by_none")),
        ]
    )
    audits = [acc.audit_native_frame(1, frame_a), acc.audit_native_frame(2, frame_b)]
    hints = acc.compute_cross_frame_hints(audits)
    shifts = hints["large_shift_hints"]
    assert len(shifts) == 1
    assert shifts[0]["group_id"] == 3
    assert shifts[0]["from_frame"] == 1 and shifts[0]["to_frame"] == 2
    assert shifts[0]["center_shift_px"] == pytest.approx(500.0)
