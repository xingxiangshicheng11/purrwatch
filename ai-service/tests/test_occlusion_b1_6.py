"""Stage B1.6 测试：Eating 关键帧属性传播（合成框/合成跟踪，不加载真实模型/视频）。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from scripts import propagate_eating_attributes as prop
from scripts.preannotate_occlusion_frames import IMAGE_FLAG_KEYS, LABEL_FLAG_KEYS
from scripts.smart_attribute_preannotate import VideoTracking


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
    score: float | None = None,
    review_status: str = "pending",
    description: str = "",
) -> dict[str, Any]:
    return {
        "review_status": review_status,
        "label": "cat",
        "score": score,
        "points": _points(bbox),
        "group_id": gid,
        "description": description,
        "difficult": False,
        "shape_type": "rectangle",
        "flags": flags if flags is not None else _flags(),
        "attributes": {},
        "kie_linking": [],
    }


def _frame(shapes: list[dict[str, Any]], *, image_flag: str | None = None, checked: Any = False) -> dict[str, Any]:
    return {
        "version": "4.3.5",
        "flags": _top_flags(f"occlusion_{image_flag}") if image_flag else _top_flags(),
        "checked": checked,
        "shapes": shapes,
        "imagePath": "frame.png",
        "imageData": None,
        "imageHeight": 1440,
        "imageWidth": 2560,
        "description": "",
    }


def _tracking(frames: dict[int, list[dict[str, Any]]]) -> VideoTracking:
    ids = sorted({d["track_id"] for dets in frames.values() for d in dets})
    return VideoTracking("eating", Path("dummy.mp4"), max(frames) if frames else 0, frames, 0.0, tuple(ids))


def _dets(boxes: list[tuple[int, list[float]]]) -> list[dict[str, Any]]:
    return [{"track_id": tid, "bbox": bbox, "confidence": 0.9} for tid, bbox in boxes]


# ---------------------------------------------------------------------------
# 锚点构建与身份
# ---------------------------------------------------------------------------
def test_build_anchor_track_map_only_uses_given_anchor_frames() -> None:
    bbox = [100.0, 100.0, 400.0, 500.0]
    frames = {
        20: _frame(
            [_shape(bbox, gid=2, flags=_flags("visibility_visible", "occluded_by_none"))],
            image_flag="low",
            checked=True,
        ),
        36: _frame(
            [_shape(bbox, gid=1, flags=_flags("visibility_partial", "occluded_by_none"))],
            image_flag="low",
            checked=True,
        ),
    }
    tracking = _tracking({20: _dets([(5, bbox)]), 36: _dets([(5, bbox)])})
    anchor_map = prop.build_anchor_track_map(frames, [20], tracking)
    assert anchor_map["track_to_group_id"] == {5: 2}
    assert anchor_map["anchor_frames_used"] == [20]
    # f36 不参与时（即使其 gid=1）没有被读入投票/锚点记录
    assert all(rec["frame_index"] == 20 for rec in anchor_map["anchor_records"])


def test_predict_identities_collision_and_prefilled_human() -> None:
    boxes = [{"bbox": [0, 0, 100, 100], "score": None}, {"bbox": [500, 0, 600, 100], "score": None}]
    tracking = _tracking({10: _dets([(1, boxes[0]["bbox"]), (2, boxes[1]["bbox"])])})
    # 两个 track 都被锚点映射为 gid=2 -> 同帧冲突，全部 unknown
    res = prop.predict_target_identities(10, boxes, tracking, {1: 2, 2: 2})
    assert [r["group_id"] for r in res] == [None, None]
    assert all(r["identity_collision"] is True for r in res)
    # 人工已填 gid=2 的形状优先保留；另一个候选 gid=2 视为冲突/重复 -> unknown
    res2 = prop.predict_target_identities(10, boxes, tracking, {1: 2, 2: 2}, prefilled_gids=[2, None])
    assert [r["group_id"] for r in res2] == [2, None]
    assert res2[0]["identity_reason"] == "human_prefilled_preserved"
    assert res2[1]["identity_collision"] is True


# ---------------------------------------------------------------------------
# 传播条件
# ---------------------------------------------------------------------------
def _three_cat_scene(
    offset: float = 0.0,
) -> tuple[list[dict[str, Any]], dict[int, dict[str, Any]], dict[int, int], VideoTracking]:
    # gid1 left, gid2 right, gid3 middle upper; gid3 behind gid1/gid2
    target_boxes = [
        {"bbox": [0.0, 350.0 + offset, 1250.0, 1240.0], "score": None},
        {"bbox": [1350.0, 420.0, 2560.0, 1160.0], "score": None},
        {"bbox": [1180.0, 400.0, 1700.0, 920.0], "score": None},
    ]
    anchors_data = {
        95: {
            "shapes": [
                {
                    "group_id": 1,
                    "bbox": [0.0, 360.0, 1250.0, 1240.0],
                    "visibility": "visible",
                    "occluded_by": None,
                },
                {
                    "group_id": 2,
                    "bbox": [1360.0, 420.0, 2560.0, 1160.0],
                    "visibility": "visible",
                    "occluded_by": None,
                },
                {
                    "group_id": 3,
                    "bbox": [1180.0, 395.0, 1700.0, 920.0],
                    "visibility": "partial",
                    "occluded_by": ["cat_01", "cat_02"],
                },
            ],
            "image_flag": "medium",
        }
    }
    dets = _dets(
        [
            (10, target_boxes[0]["bbox"]),
            (20, target_boxes[1]["bbox"]),
            (30, target_boxes[2]["bbox"]),
        ]
    )
    tracking = _tracking({100: dets, 120: dets})
    track_to_gid = {10: 1, 20: 2, 30: 3}
    return target_boxes, anchors_data, track_to_gid, tracking


def test_propagate_attributes_within_gap_and_valid_layout() -> None:
    boxes, anchors_data, track_to_gid, tracking = _three_cat_scene()
    out = prop.propagate_frame_attributes(100, boxes, tracking, track_to_gid, anchors_data, max_gap=10)
    assert out["anchor_frame"] == 95
    assert out["anchor_evidence"]["gap_frames"] == 5
    assert out["final_gids"] == [1, 2, 3]
    assert out["boxes"][0]["visibility_propagated"] is True
    assert out["boxes"][0]["visibility_candidate"] == "visible"
    assert out["boxes"][0]["occluded_by_propagated"] is True
    assert out["boxes"][0]["occluded_by_candidate"] is None
    assert out["boxes"][2]["visibility_candidate"] == "partial"
    assert out["boxes"][2]["occluded_by_candidate"] == ["cat_01", "cat_02"]
    assert out["image_flag_propagated"] is True
    assert out["image_flag_candidate"] == "medium"


def test_propagate_rejects_far_keyframe_and_layout_changes() -> None:
    boxes, anchors_data, track_to_gid, tracking = _three_cat_scene()
    # 1) 距离超过 max_gap（不直接复制较远关键帧属性），身份仍可来自 track 映射
    far = prop.propagate_frame_attributes(120, boxes, tracking, track_to_gid, anchors_data, max_gap=10)
    assert far["final_gids"] == [1, 2, 3]
    assert far["anchor_frame"] is None
    assert all(not b["visibility_propagated"] and not b["occluded_by_propagated"] for b in far["boxes"])
    assert far["image_flag_propagated"] is False
    assert "no_anchor_within_max_gap" in far["anchor_evidence"]["reason"]

    # 2) bbox 位置变化过大 -> 布局不匹配，不传播属性
    moved_boxes = [dict(b) for b in boxes]
    moved_boxes[0]["bbox"] = [0.0, 800.0, 600.0, 1400.0]  # 与 anchor 的 gid1 框 IoU 过低
    moved_tracking = _tracking(
        {
            100: _dets(
                [
                    (10, moved_boxes[0]["bbox"]),
                    (20, moved_boxes[1]["bbox"]),
                    (30, moved_boxes[2]["bbox"]),
                ]
            )
        }
    )
    moved = prop.propagate_frame_attributes(100, moved_boxes, moved_tracking, track_to_gid, anchors_data, max_gap=10)
    assert moved["final_gids"] == [1, 2, 3]
    assert moved["anchor_frame"] is None
    assert "box_iou_below_threshold" in moved["anchor_evidence"]["reason"]
    assert all(not b["visibility_propagated"] for b in moved["boxes"])

    # 3) 重叠几何变化过大 -> 拒绝
    shifted_boxes = [dict(b) for b in boxes]
    shifted_boxes[1]["bbox"] = [1000.0, 420.0, 2560.0, 1160.0]  # 自身 IoU 仍够，但与 gid1 的重叠改变
    shifted_tracking = _tracking(
        {
            100: _dets(
                [
                    (10, shifted_boxes[0]["bbox"]),
                    (20, shifted_boxes[1]["bbox"]),
                    (30, shifted_boxes[2]["bbox"]),
                ]
            )
        }
    )
    changed = prop.propagate_frame_attributes(
        100, shifted_boxes, shifted_tracking, track_to_gid, anchors_data, max_gap=10, max_pair_diff=0.05
    )
    assert changed["anchor_frame"] is None
    assert "overlap_geometry_changed" in changed["anchor_evidence"]["reason"]


def test_propagate_occluded_by_reference_validation_prevents_dangling() -> None:
    boxes = [
        {"bbox": [0.0, 350.0, 1250.0, 1240.0], "score": None},
        {"bbox": [1180.0, 400.0, 1700.0, 920.0], "score": None},
    ]
    anchors_data = {
        95: {
            "shapes": [
                {"group_id": 1, "bbox": [0.0, 360.0, 1250.0, 1240.0], "visibility": "visible", "occluded_by": None},
                {
                    "group_id": 3,
                    "bbox": [1180.0, 395.0, 1700.0, 920.0],
                    "visibility": "partial",
                    "occluded_by": ["cat_01", "cat_02"],  # 目标帧无 cat_02
                },
            ],
            "image_flag": "medium",
        }
    }
    tracking = _tracking({100: _dets([(10, boxes[0]["bbox"]), (30, boxes[1]["bbox"])])})
    out = prop.propagate_frame_attributes(100, boxes, tracking, {10: 1, 30: 3}, anchors_data, max_gap=10)
    assert out["final_gids"] == [1, 3]
    # 遮挡来源引用不存在的 cat_02 -> 不传播 occluded_by（不产生悬空引用），visibility 仍可传播
    assert out["boxes"][1]["visibility_propagated"] is True
    assert out["boxes"][1]["occluded_by_propagated"] is False
    assert "occluder_identity_unavailable" in out["boxes"][1]["occluded_by_reason"]


# ---------------------------------------------------------------------------
# 指标统计
# ---------------------------------------------------------------------------
def test_compute_metrics_counts_coverage_accuracy_and_errors() -> None:
    predictions = {
        1: {
            "frame_index": 1,
            "anchor_frame": 0,
            "image_flag_propagated": True,
            "image_flag_candidate": "medium",
            "boxes": [
                {
                    "group_id": 1,
                    "visibility_propagated": True,
                    "visibility_candidate": "visible",
                    "occluded_by_propagated": True,
                    "occluded_by_candidate": None,
                },
                {
                    "group_id": None,
                    "visibility_propagated": False,
                    "visibility_candidate": None,
                    "occluded_by_propagated": False,
                    "occluded_by_candidate": None,
                },
            ],
        }
    }
    human = {
        1: {
            "image_flag": "low",  # 传播错误
            "shapes": [
                {"group_id": 1, "visibility": "visible", "occluded_by": None},  # 三项正确
                {"group_id": 2, "visibility": "partial", "occluded_by": ["cat_01"]},  # 全部未知
            ],
        }
    }
    metrics = prop.compute_metrics(predictions, human)
    counts = metrics["fields"]
    assert counts["group_id"] == {
        "total": 2,
        "known": 1,
        "correct": 1,
        "wrong": 0,
        "unknown": 1,
        "coverage": 0.5,
        "accuracy_known": 1.0,
        "accuracy_all": 0.5,
    }
    assert counts["image_flag"]["known"] == 1 and counts["image_flag"]["wrong"] == 1
    assert metrics["total_fields"] == 7  # 2 boxes*3 + 1 frame
    assert metrics["correct_fields"] == 3
    assert metrics["wrong_fields"] == 1
    assert metrics["unknown_fields"] == 3
    assert metrics["needs_human_modification"] == 4
    assert len(metrics["errors"]) == 1


# ---------------------------------------------------------------------------
# 部分人工标注保护合并
# ---------------------------------------------------------------------------
def _partial_source() -> dict[str, Any]:
    return _frame(
        [
            _shape(
                [0.0, 350.0, 1250.0, 1240.0],
                gid=1,
                flags=_flags("visibility_visible", "occluded_by_none"),
                score=0.9,
                description="人工备注",
            ),
            _shape([1180.0, 400.0, 1700.0, 920.0]),  # 缺失全部属性
        ],
        image_flag="medium",
        checked=True,
    )


def _propagated_for_partial(
    final_gids: list[int | None], *, vis: str | None = "partial", occ: Any = None
) -> dict[str, Any]:
    return {
        "frame_index": 164,
        "anchor_frame": 160,
        "anchor_evidence": {"selected_anchor_frame": 160, "gap_frames": 4, "reason": "ok"},
        "final_gids": final_gids,
        "boxes": [
            {
                "index": 0,
                "group_id": final_gids[0],
                "identity_reason": "human_prefilled_preserved",
                "visibility_propagated": True,
                "visibility_candidate": "visible",
                "visibility_reason": "propagated_from_keyframe",
                "occluded_by_propagated": True,
                "occluded_by_candidate": None,
                "occluded_by_reason": "propagated_from_keyframe",
            },
            {
                "index": 1,
                "group_id": final_gids[1],
                "identity_reason": "anchor_track_vote" if final_gids[1] is not None else "no_anchor_track_match",
                "visibility_propagated": vis is not None,
                "visibility_candidate": vis,
                "visibility_reason": "propagated_from_keyframe" if vis is not None else "no_anchor_within_max_gap_35",
                "occluded_by_propagated": occ is not None,
                "occluded_by_candidate": occ,
                "occluded_by_reason": "propagated_from_keyframe" if occ is not None else "no_anchor_within_max_gap_35",
            },
        ],
        "image_flag_propagated": True,
        "image_flag_candidate": "low",  # 人工已填 medium，应被保护
        "image_flag_reason": "ok",
    }


def test_merge_propagated_preserves_human_fields_and_marks_ai_added_unreviewed() -> None:
    source = _partial_source()
    propagated = _propagated_for_partial([1, 3], vis="partial", occ=["cat_01"])
    merged, sources = prop.merge_propagated_partial_frame(source, propagated)
    # 人工 shape0 与 Image Flag/bbox 原样保留
    assert merged["shapes"][0] == source["shapes"][0]
    assert merged["flags"] == _top_flags("occlusion_medium")
    assert merged["shapes"][1]["group_id"] == 3
    assert merged["shapes"][1]["flags"] == _flags("visibility_partial", "occluded_by_cat_01")
    assert merged["shapes"][1]["points"] == source["shapes"][1]["points"]
    assert merged["checked"] is False  # 有 AI 新增属性
    assert sources["ai_added"] is True
    assert sources["shapes"][0]["sources"] == {"group_id": "human", "visibility": "human", "occluded_by": "human"}
    assert sources["shapes"][1]["sources"] == {
        "group_id": "ai_candidate",
        "visibility": "ai_candidate",
        "occluded_by": "ai_candidate",
    }
    assert sources["frame"]["occlusion_level"] == "human"
    assert sources["frame"]["new_checked"] is False
    assert sources["human_fields_preserved"] is True


def test_merge_propagated_preserves_explicit_unknown_and_unfilled_fields() -> None:
    source = _frame(
        [
            _shape(
                [0.0, 350.0, 1250.0, 1240.0],
                gid=1,
                flags=_flags("visibility_unknown", "occluded_by_unknown"),
            ),
            _shape([1180.0, 400.0, 1700.0, 920.0]),  # 缺失且无传播
        ],
        image_flag="medium",
        checked=True,
    )
    propagated = _propagated_for_partial([1, None], vis=None, occ=None)
    merged, sources = prop.merge_propagated_partial_frame(source, propagated)
    # 显式人工 unknown 保留
    assert merged["shapes"][0]["flags"] == _flags("visibility_unknown", "occluded_by_unknown")
    # shape1 无传播：保持 unfilled（group null、flags 全 false）
    assert merged["shapes"][1]["group_id"] is None
    assert merged["shapes"][1]["flags"] == _flags()
    assert all(v is False for v in merged["shapes"][1]["flags"].values())
    sources1 = sources["shapes"][1]["sources"]
    assert sources1 == {"group_id": "unfilled", "visibility": "unfilled", "occluded_by": "unfilled"}
    assert sources["shapes"][0]["sources"] == {"group_id": "human", "visibility": "human", "occluded_by": "human"}
    # shape1 仍保持与源相同（没有新增 AI 属性），只有显式未知人工 shape0 的 group 已经人工填好；无 AI 新增 -> checked 保留
    assert sources["ai_added"] is False
    assert merged["checked"] is True
    assert sources["human_fields_preserved"] is True


def test_merge_propagated_only_fills_missing_group_without_duplicate() -> None:
    source = _frame(
        [
            _shape([0.0, 350.0, 1250.0, 1240.0], gid=1, flags=_flags("visibility_visible", "occluded_by_none")),
            _shape([1180.0, 400.0, 1700.0, 920.0]),
        ],
        image_flag="medium",
        checked=True,
    )
    # 传播候选与人工 shape0 的 gid=1 重复；merge 层 final_gids 已由 predictor 清为 None
    propagated = _propagated_for_partial([1, None], vis="partial", occ=["cat_01"])
    merged, sources = prop.merge_propagated_partial_frame(source, propagated)
    assert merged["shapes"][1]["group_id"] is None
    assert sources["shapes"][1]["sources"]["group_id"] == "unfilled"
    # 但 visibility/occluded_by 仍可传播（遮挡来源 cat_01 在目标帧存在）
    assert merged["shapes"][1]["flags"] == _flags("visibility_partial", "occluded_by_cat_01")
    assert merged["checked"] is False


def test_extract_attribute_values() -> None:
    assert prop.extract_visibility_value(_flags("visibility_partial")) == "partial"
    assert prop.extract_occluded_by_value(_flags("occluded_by_none")) is None
    assert prop.extract_occluded_by_value(_flags("occluded_by_unknown")) == "unknown"
    assert prop.extract_occluded_by_value(_flags("occluded_by_cat_02", "occluded_by_cat_01")) == ["cat_01", "cat_02"]
    assert prop.extract_image_flag_value(_top_flags("occlusion_medium")) == "medium"


def test_verify_source_backup_detects_change(tmp_path: Path) -> None:
    batch = tmp_path / "batch"
    batch.mkdir()
    files = []
    for i in range(143):
        p = batch / f"f_{i:03d}.json"
        p.write_text("{}", encoding="utf-8")
        files.append({"source_path": str(p), "source_sha256": prop._sha256_file(p)})
    manifest_path = tmp_path / "backup_manifest.json"
    manifest_path.write_text(json.dumps({"files": files}), encoding="utf-8")
    result = prop.verify_source_backup(batch, manifest_path)
    assert result["all_match"] is True and result["total_files"] == 143
    (batch / "f_000.json").write_text('{"changed": true}', encoding="utf-8")
    with pytest.raises(prop.PropagationError, match="备份不一致"):
        prop.verify_source_backup(batch, manifest_path)


def test_verify_validation_advantage_gate_requires_clear_improvement(tmp_path: Path) -> None:
    path = tmp_path / "validation_metrics.json"

    def _write(comp: dict[str, int]) -> None:
        path.write_text(
            json.dumps({"stage": "B1.6", "mode": "validate", "comparison_vs_b15": comp}),
            encoding="utf-8",
        )

    # 明显优于 B1.5：正确数上升、人工修改数降幅 >=20%、错误传播 <=25%
    _write(
        {
            "correct_fields_b16": 212,
            "correct_fields_b15": 186,
            "manual_fields_b16": 48,
            "manual_fields_b15": 74,
            "wrong_fields_b16": 4,
            "wrong_fields_b15": 50,
        }
    )
    gate = prop.verify_validation_advantage(path)
    assert gate["passed"] is True
    assert gate["manual_fields_reduction"] == 26
    assert gate["validation_metrics_sha256"] == prop._sha256_file(path)

    # 仅有微小改进（人工修改只少 1 项）-> 拒绝
    _write(
        {
            "correct_fields_b16": 187,
            "correct_fields_b15": 186,
            "manual_fields_b16": 73,
            "manual_fields_b15": 74,
            "wrong_fields_b16": 10,
            "wrong_fields_b15": 50,
        }
    )
    with pytest.raises(prop.PropagationError, match="未明显优于"):
        prop.verify_validation_advantage(path)

    # 错误传播仍很多 -> 拒绝
    _write(
        {
            "correct_fields_b16": 230,
            "correct_fields_b15": 186,
            "manual_fields_b16": 30,
            "manual_fields_b15": 74,
            "wrong_fields_b16": 20,
            "wrong_fields_b15": 50,
        }
    )
    with pytest.raises(prop.PropagationError, match="未明显优于"):
        prop.verify_validation_advantage(path)


def test_holdout_blocks_cover_all_26_complete_frames() -> None:
    frames = sorted(fi for _name, block in prop.HOLDOUT_BLOCKS for fi in block)
    assert frames == [
        1,
        36,
        37,
        38,
        39,
        66,
        67,
        68,
        73,
        129,
        130,
        131,
        132,
        133,
        145,
        146,
        147,
        148,
        149,
        150,
        160,
        161,
        162,
        163,
        164,
        249,
    ]
    assert len(frames) == len(set(frames)) == 26
