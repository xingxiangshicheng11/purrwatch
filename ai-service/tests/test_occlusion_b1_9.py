"""Stage B1.9 测试：多视频属性传播泛化模块（合成数据，不加载真实模型/视频）。"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from scripts import multi_video_attribute_propagation as prop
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
    review_status: str = "pending",
    description: str = "",
) -> dict[str, Any]:
    return {
        "review_status": review_status,
        "label": "cat",
        "score": 0.9,
        "points": _points(bbox),
        "group_id": gid,
        "description": description,
        "difficult": False,
        "shape_type": "rectangle",
        "flags": flags if flags is not None else _flags(),
        "attributes": {},
        "kie_linking": [],
    }


def _frame(
    shapes: list[dict[str, Any]], *, image_flag: str | None = None, checked: bool = True, description: str = ""
) -> dict[str, Any]:
    return {
        "version": "4.3.5",
        "flags": _top_flags(f"occlusion_{image_flag}") if image_flag else _top_flags(),
        "checked": checked,
        "shapes": shapes,
        "imagePath": "frame.png",
        "imageData": None,
        "imageHeight": 1440,
        "imageWidth": 2560,
        "description": description,
    }


def _dets(items: list[tuple[int, list[float]]]) -> list[dict[str, Any]]:
    return [{"track_id": tid, "bbox": bbox, "confidence": 0.9} for tid, bbox in items]


def _tracking(frames: dict[int, list[dict[str, Any]]]) -> VideoTracking:
    ids = sorted({d["track_id"] for dets in frames.values() for d in dets})
    return VideoTracking("demo", Path("dummy.mp4"), max(frames) if frames else 0, frames, 0.0, tuple(ids))


def _record(fi: int, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "frame_index": fi,
        "filename": f"demo_frame_{fi:06d}.png",
        "json_path": Path(f"frame_{fi:06d}.json"),
        "png_path": Path(f"frame_{fi:06d}.png"),
        "png_exists": True,
        "data": data,
        "state": "reviewed" if data.get("checked") else "partial_human",
    }


def test_strict_audit_keyframes_detects_missing_fields_and_bbox_oob() -> None:
    meta = {"width": 2560, "height": 1440}
    anchor = _frame(
        [_shape([100.0, 100.0, 500.0, 600.0], gid=1, flags=_flags("visibility_visible", "occluded_by_none"))],
        image_flag="low",
    )
    bad = _frame(
        [_shape([100.0, 100.0, 2560.8, 600.0], gid=1)],  # 缺 visibility/occluded_by + bbox 越界
        image_flag=None,  # 缺 Image Flag
    )
    records = {1: _record(1, anchor), 2: _record(2, bad)}
    tracking = _tracking(
        {
            1: _dets([(1, [100.0, 100.0, 500.0, 600.0])]),
            2: _dets([(1, [100.0, 100.0, 2560.8, 600.0])]),
        }
    )
    spec = prop.VideoSpec("demo", Path("meta.json"), Path("."), (1, 2))
    result = prop.strict_audit_keyframes(spec, meta, records, tracking)
    assert result["accepted"] is False
    assert result["missing_fields_count"] == 2  # visibility + occluded_by（shape 级缺失字段）
    assert result["image_flag_missing_or_invalid_frames"] == [2]
    assert result["bbox_oob_count"] == 1
    assert result["hard_issue_count"] >= 2  # bbox oob + invalid image flag count
    assert any("缺失属性" in reason for reason in result["blocking_reasons"])
    assert any("Image Flags" in reason for reason in result["blocking_reasons"])
    assert any("bbox 越界" in reason for reason in result["blocking_reasons"])


def test_variable_shape_propagation_requires_equal_gid_set_and_blocks_image_flag_on_unknown() -> None:
    # 锚点 3 只猫, 目标 2 只猫：不得传播属性/整帧 Image Flag
    anchor3 = prop.frame_attr_record(
        _frame(
            [
                _shape([0.0, 300.0, 800.0, 1200.0], gid=1, flags=_flags("visibility_visible", "occluded_by_none")),
                _shape([900.0, 300.0, 1700.0, 1200.0], gid=2, flags=_flags("visibility_visible", "occluded_by_none")),
                _shape([1750.0, 300.0, 2500.0, 1200.0], gid=3, flags=_flags("visibility_visible", "occluded_by_none")),
            ],
            image_flag="medium",
        )
    )
    target_boxes = [
        {"bbox": [0.0, 300.0, 800.0, 1200.0], "score": None},
        {"bbox": [900.0, 300.0, 1700.0, 1200.0], "score": None},
    ]
    tracking = _tracking({15: _dets([(10, target_boxes[0]["bbox"]), (20, target_boxes[1]["bbox"])])})
    out = prop.propagate_frame_attributes(15, target_boxes, tracking, {10: 1, 20: 2}, {10: anchor3}, max_gap=10)
    assert out["final_gids"] == [1, 2]
    assert out["anchor_frame"] is None
    assert out["anchor_evidence"]["reason"] == "anchor_gid_set_mismatch_or_incomplete"
    assert all(not box["visibility_propagated"] and not box["occluded_by_propagated"] for box in out["boxes"])
    assert out["image_flag_propagated"] is False
    assert out["image_flag_reason"] == "anchor_gid_set_mismatch_or_incomplete"

    # 2 只猫与 2 只猫锚点（同 gid 集合）正常传播
    anchor2 = prop.frame_attr_record(
        _frame(
            [
                _shape([0.0, 300.0, 800.0, 1200.0], gid=1, flags=_flags("visibility_visible", "occluded_by_none")),
                _shape([900.0, 300.0, 1700.0, 1200.0], gid=2, flags=_flags("visibility_partial", "occluded_by_cat_01")),
            ],
            image_flag="low",
        )
    )
    ok = prop.propagate_frame_attributes(15, target_boxes, tracking, {10: 1, 20: 2}, {11: anchor2}, max_gap=10)
    assert ok["anchor_frame"] == 11
    assert ok["boxes"][0]["visibility_candidate"] == "visible"
    assert ok["boxes"][1]["occluded_by_candidate"] == "cat_01"
    assert ok["image_flag_propagated"] is True
    assert ok["image_flag_candidate"] == "low"

    # 目标有身份未识别 -> 不传播任何属性/Image Flag（Group ID 仍可独立给出）
    unknown_boxes = [
        {"bbox": [0.0, 300.0, 800.0, 1200.0], "score": None},
        {"bbox": [1900.0, 300.0, 2500.0, 1200.0], "score": None},
    ]
    unknown_tracking = _tracking({15: _dets([(10, unknown_boxes[0]["bbox"])])})
    unknown_out = prop.propagate_frame_attributes(
        15, unknown_boxes, unknown_tracking, {10: 1, 20: 2}, {11: anchor2}, max_gap=10
    )
    assert unknown_out["final_gids"] == [1, None]
    assert unknown_out["anchor_frame"] is None
    assert unknown_out["anchor_evidence"]["reason"] == "target_identity_incomplete"
    assert unknown_out["boxes"][0]["group_id"] == 1
    assert unknown_out["boxes"][0]["visibility_propagated"] is False
    assert unknown_out["image_flag_propagated"] is False

    # 同帧重复身份冲突清除为 unknown
    collision_tracking = _tracking({15: _dets([(10, target_boxes[0]["bbox"]), (20, target_boxes[1]["bbox"])])})
    collision = prop.predict_identities(15, target_boxes, collision_tracking, {10: 2, 20: 2})
    assert [item["group_id"] for item in collision] == [None, None]
    assert all(item["identity_collision"] for item in collision)


def test_occluded_by_self_and_dangling_reference_not_propagated() -> None:
    target_boxes = [
        {"bbox": [0.0, 300.0, 800.0, 1200.0], "score": None},
        {"bbox": [900.0, 300.0, 1700.0, 1200.0], "score": None},
    ]
    tracking = _tracking({20: _dets([(1, target_boxes[0]["bbox"]), (2, target_boxes[1]["bbox"])])})
    # 锚点 gid2 的遮挡来源包含目标帧不存在的 cat_03 -> 不传播 occluded_by
    anchor_dangling = prop.frame_attr_record(
        _frame(
            [
                _shape([0.0, 300.0, 800.0, 1200.0], gid=1, flags=_flags("visibility_visible", "occluded_by_none")),
                _shape([900.0, 300.0, 1700.0, 1200.0], gid=2, flags=_flags("visibility_partial", "occluded_by_cat_03")),
            ],
            image_flag="low",
        )
    )
    out = prop.propagate_frame_attributes(20, target_boxes, tracking, {1: 1, 2: 2}, {15: anchor_dangling}, max_gap=10)
    assert out["anchor_frame"] == 15
    assert out["boxes"][1]["visibility_propagated"] is True
    assert out["boxes"][1]["occluded_by_propagated"] is False
    assert "occluder_identity_unavailable" in out["boxes"][1]["occluded_by_reason"]
    # 自指引用同样拒绝
    assert prop.occluder_references_valid("cat_02", [1, 2], 2) is False
    assert prop.occluder_references_valid(["cat_01", "cat_02"], [1, 2], 2) is False
    assert prop.occluder_references_valid(None, [1, 2], 2) is True
    assert prop.occluder_references_valid(["cat_01", "other"], [1, 2], 2) is True


def test_merge_candidate_frame_preserves_human_fields_explicit_unknown_and_unfilled() -> None:
    source = _frame(
        [
            _shape(
                [0.0, 300.0, 800.0, 1200.0],
                gid=1,
                flags=_flags("visibility_unknown", "occluded_by_unknown"),
                description="人工备注",
                review_status="pending",
            ),
            _shape([900.0, 300.0, 1700.0, 1200.0]),  # 全缺失
            _shape([1750.0, 300.0, 2500.0, 1200.0]),  # 身份不可靠 -> 保持 unfilled
        ],
        image_flag="medium",
        checked=True,
        description="frame note",
    )
    source["shapes"][0]["score"] = 0.88
    propagated = {
        "frame_index": 30,
        "anchor_frame": 25,
        "anchor_evidence": {"selected_anchor_frame": 25, "gap_frames": 5, "reason": "ok"},
        "final_gids": [1, 2, None],
        "boxes": [
            {
                "index": 0,
                "group_id": 1,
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
                "group_id": 2,
                "identity_reason": "anchor_track_vote",
                "visibility_propagated": True,
                "visibility_candidate": "partial",
                "visibility_reason": "propagated_from_keyframe",
                "occluded_by_propagated": True,
                "occluded_by_candidate": ["cat_01"],
                "occluded_by_reason": "propagated_from_keyframe",
            },
            {
                "index": 2,
                "group_id": None,
                "identity_reason": "no_anchor_track_match",
                "visibility_propagated": False,
                "visibility_candidate": None,
                "visibility_reason": "identity_unknown:no_anchor_track_match",
                "occluded_by_propagated": False,
                "occluded_by_candidate": None,
                "occluded_by_reason": "identity_unknown:no_anchor_track_match",
            },
        ],
        "image_flag_propagated": True,
        "image_flag_candidate": "low",
        "image_flag_reason": "propagated_from_keyframe",
    }
    merged, sources = prop.merge_candidate_frame(source, propagated)
    # 人工 shape/bbox/属性/flags/显式 unknown 原样
    assert merged["shapes"][0] == source["shapes"][0]
    assert merged["shapes"][0]["flags"] == _flags("visibility_unknown", "occluded_by_unknown")
    assert merged["flags"] == _top_flags("occlusion_medium")
    assert merged["description"] == "frame note"
    # AI 仅补 shape1 缺失字段
    assert merged["shapes"][1]["group_id"] == 2
    assert merged["shapes"][1]["flags"] == _flags("visibility_partial", "occluded_by_cat_01")
    assert merged["shapes"][1]["points"] == source["shapes"][1]["points"]
    assert merged["shapes"][1]["review_status"] == "pending"
    # shape2 不可靠身份 -> unfilled，不凭空生成
    assert merged["shapes"][2] == source["shapes"][2]
    assert merged["checked"] is False
    assert sources["ai_added"] is True
    assert sources["shapes"][0]["sources"] == {"group_id": "human", "visibility": "human", "occluded_by": "human"}
    assert sources["shapes"][1]["sources"] == {
        "group_id": "ai_candidate",
        "visibility": "ai_candidate",
        "occluded_by": "ai_candidate",
    }
    assert sources["shapes"][2]["sources"] == {
        "group_id": "unfilled",
        "visibility": "unfilled",
        "occluded_by": "unfilled",
    }
    assert sources["frame"]["occlusion_level"] == "human"
    # 原始 source 未被原地修改
    assert source["shapes"][1]["group_id"] is None


def test_assess_boxes_vs_tracking_detects_missed_merged_and_oob() -> None:
    tracking = _tracking(
        {
            40: _dets(
                [
                    (1, [100.0, 100.0, 600.0, 600.0]),
                    (2, [700.0, 100.0, 1200.0, 600.0]),
                ]
            )
        }
    )
    boxes = [
        [90.0, 90.0, 1210.0, 610.0],  # 合并框覆盖两个检测
        [2560.5, 100.0, 2700.0, 500.0],  # 越界 + 无跟踪匹配
    ]
    result = prop.assess_boxes_vs_tracking(40, boxes, tracking, width=2560, height=1440)
    assert result["source_box_count"] == 2
    assert result["tracking_detection_count"] == 2
    assert result["requires_bbox_review"] is True
    assert result["risk_score"] > 0
    # 大框匹配到某个 det（IoU 可能>=0.45），但仍有越界框/合并/未匹配
    assert result["bbox_oob_boxes"] and result["bbox_oob_boxes"][0]["box_index"] == 1
    assert len(result["unmatched_tracking_detections"]) >= 1 or len(result["unmatched_source_boxes"]) >= 1


def test_leave_one_keyframe_out_validation_excludes_holdout_from_anchors(tmp_path: Path) -> None:
    meta = {
        "video": "demo.mp4",
        "video_key": "demo",
        "fps": 30.0,
        "width": 2560,
        "height": 1440,
        "frames": [
            {"frame_index": 10, "filename": "demo_frame_000010.png", "timestamp_ms": 0},
            {"frame_index": 12, "filename": "demo_frame_000012.png", "timestamp_ms": 66},
            {"frame_index": 14, "filename": "demo_frame_000014.png", "timestamp_ms": 133},
        ],
    }
    records = {}
    tracking_frames = {}
    for idx, fi in enumerate((10, 12, 14)):
        box = [100.0, 100.0, 900.0, 1200.0]
        data = _frame(
            [_shape(box, gid=1, flags=_flags("visibility_visible", "occluded_by_none"))],
            image_flag=["low", "medium", "high"][idx],
        )
        records[fi] = _record(fi, data)
        tracking_frames[fi] = _dets([(1, box)])
    tracking = _tracking(tracking_frames)
    spec = prop.VideoSpec("demo", Path("meta.json"), Path("."), (10, 12, 14))
    validation = prop.run_leave_one_keyframe_out_validation(spec, meta, records, tracking)
    assert len(validation["folds"]) == 3
    for fold in validation["folds"]:
        holdout = fold["holdout_frame"]
        assert fold["heldout_excluded_from_anchors"] is True
        assert holdout not in fold["usable_shape_anchor_frames"]
        assert fold["validation_labels_read_after_prediction"] is True
        assert fold["b16_anchor_frame"] != holdout
    # 同条件 B1.5 vs B1.6 泛化均有统计
    assert validation["b16_generalized"]["total_fields"] == 12  # 3 帧 * (1 shape*3 + 1 image flag)
    assert validation["b15_same_conditions"]["total_fields"] == 12
    assert "comparison" in validation


def test_candidate_gate_requires_keyframe_acceptance_and_validation_advantage() -> None:
    failed_acceptance = {"accepted": False, "blocking_reasons": ["关键帧未达到严格 reviewed"]}
    validation = {
        "comparison": {
            "correct_fields_b16": 20,
            "correct_fields_b15": 10,
            "manual_fields_b16": 5,
            "manual_fields_b15": 15,
            "wrong_fields_b16": 0,
            "wrong_fields_b15": 4,
        }
    }
    gate = prop.evaluate_candidate_gate(failed_acceptance, validation)
    assert gate["passed"] is False
    assert any("关键帧严格验收未通过" in reason for reason in gate["reasons"])
    accepted = {"accepted": True, "blocking_reasons": []}
    assert prop.evaluate_candidate_gate(accepted, validation)["passed"] is True
    weak = copy.deepcopy(validation)
    weak["comparison"]["manual_fields_b16"] = 14  # 仅减少 1/15，不达 20% 门槛
    assert prop.evaluate_candidate_gate(accepted, weak)["passed"] is False
