"""Stage B1.5 测试：智能属性预测核心、锚点排除验证帧、部分人工标注保护合并（合成数据，不加载真实模型）。"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from scripts import smart_attribute_preannotate as smart
from scripts.preannotate_occlusion_frames import IMAGE_FLAG_KEYS, LABEL_FLAG_KEYS


def _flags(*selected: str) -> dict[str, bool]:
    flags = {key: False for key in LABEL_FLAG_KEYS}
    for key in selected:
        assert key in flags
        flags[key] = True
    return flags


def _top_flags(*selected: str) -> dict[str, bool]:
    flags = {key: False for key in IMAGE_FLAG_KEYS}
    for key in selected:
        assert key in flags
        flags[key] = True
    return flags


def _rect_points(bbox: list[float]) -> list[list[float]]:
    return smart._rect_points(bbox)


def _shape(
    shape_index: int,
    *,
    group_id: Any = None,
    flags: dict[str, bool] | None = None,
    bbox: list[float] | None = None,
    score: float | None = None,
    description: str = "",
    attributes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if bbox is None:
        bbox = [10.0 + shape_index * 50, 10.0, 40.0 + shape_index * 50, 60.0]
    return {
        "review_status": "pending",
        "label": "cat",
        "score": score,
        "points": _rect_points(bbox),
        "group_id": group_id,
        "description": description,
        "difficult": False,
        "shape_type": "rectangle",
        "flags": flags if flags is not None else _flags(),
        "attributes": attributes or {},
        "kie_linking": [],
    }


def _frame_json(
    shapes: list[dict[str, Any]], *, top_flags: dict[str, bool] | None = None, checked: Any = False
) -> dict[str, Any]:
    return {
        "version": "4.3.5",
        "flags": top_flags if top_flags is not None else _top_flags(),
        "checked": checked,
        "shapes": shapes,
        "imagePath": "frame.png",
        "imageData": None,
        "imageHeight": 1000,
        "imageWidth": 1000,
        "description": "",
    }


def _tracking(key: str = "Multiple_cats", frames: dict[int, list[dict[str, Any]]] | None = None) -> smart.VideoTracking:
    frames = frames or {}
    track_ids = sorted({d["track_id"] for dets in frames.values() for d in dets if d.get("track_id") is not None})
    return smart.VideoTracking(
        video_key=key,
        video_path=Path("dummy.mp4"),
        frame_count=max(frames) if frames else 0,
        frames=frames,
        elapsed_seconds=0.0,
        track_ids=tuple(track_ids),
    )


# ---------------------------------------------------------------------------
# 进度分类
# ---------------------------------------------------------------------------
def test_classify_frame_states() -> None:
    unannotated = _frame_json([_shape(0), _shape(1)])
    assert smart.classify_frame_state(unannotated)["state"] == "unannotated"

    partial = _frame_json(
        [
            _shape(0, group_id=3, flags=_flags("visibility_partial", "occluded_by_cat_01")),
            _shape(1),
        ],
        top_flags=_top_flags("occlusion_medium"),
        checked=True,
    )
    assert smart.classify_frame_state(partial)["state"] == "partial_human"

    complete_unchecked = _frame_json(
        [
            _shape(0, group_id=1, flags=_flags("visibility_visible", "occluded_by_none")),
            _shape(1, group_id=2, flags=_flags("visibility_partial", "occluded_by_cat_01")),
        ],
        top_flags=_top_flags("occlusion_low"),
        checked=False,
    )
    assert smart.classify_frame_state(complete_unchecked)["state"] == "human_complete"

    reviewed = copy.deepcopy(complete_unchecked)
    reviewed["checked"] = True
    assert smart.classify_frame_state(reviewed)["state"] == "reviewed"

    # 显式 unknown 是合法人工值（算已填），不应当成未填
    explicit_unknown = _frame_json(
        [_shape(0, group_id=1, flags=_flags("visibility_unknown", "occluded_by_unknown"))],
        top_flags=_top_flags("occlusion_unknown"),
        checked=True,
    )
    assert smart.classify_frame_state(explicit_unknown)["state"] == "reviewed"


# ---------------------------------------------------------------------------
# 属性预测核心
# ---------------------------------------------------------------------------
def test_predict_no_overlap_is_visible_none() -> None:
    boxes = [
        {"bbox": [0, 300, 200, 900], "score": 0.8},
        {"bbox": [600, 300, 800, 900], "score": 0.7},
    ]
    pred = smart.predict_frame_attributes(5, 1000, 1000, boxes, _tracking(), {})
    assert pred["image_occlusion_level"] == "none"
    for box in pred["boxes"]:
        assert box["visibility"] == "visible"
        assert box["occluded_by"] is None
        assert box["blocked_fraction"] == 0.0


def test_predict_vertical_overlap_direction_and_identity_resolution() -> None:
    behind = [150, 300, 350, 800]  # smaller bottom y -> farther / behind
    front = [100, 500, 400, 900]  # larger bottom y -> closer / front
    tracking = _tracking(
        frames={
            7: [{"track_id": 10, "bbox": behind, "confidence": 0.8}, {"track_id": 20, "bbox": front, "confidence": 0.9}]
        }
    )
    boxes = [{"bbox": behind, "score": None}, {"bbox": front, "score": None}]
    pred = smart.predict_frame_attributes(7, 1000, 1000, boxes, tracking, {10: 1, 20: 2})
    assert [b["group_id_candidate"] for b in pred["boxes"]] == [1, 2]
    assert pred["boxes"][0]["visibility"] == "heavy"  # blocked_fraction ~0.6
    assert pred["boxes"][0]["occluded_by"] == "cat_02"
    assert pred["boxes"][1]["visibility"] == "visible"
    assert pred["boxes"][1]["occluded_by"] is None
    assert pred["image_occlusion_level"] == "high"

    # 遮挡者身份未知 -> 被遮者 occluded_by=unknown，不编造 cat 编号
    pred_unknown = smart.predict_frame_attributes(7, 1000, 1000, boxes, tracking, {10: 1})
    assert pred_unknown["boxes"][0]["visibility"] == "heavy"
    assert pred_unknown["boxes"][0]["occluded_by"] == "unknown"
    assert pred_unknown["image_occlusion_level"] == "unknown"

    # 身份相同（自指）不会输出 cat_XX 指向自己
    pred_self = smart.predict_frame_attributes(7, 1000, 1000, boxes, tracking, {10: 2, 20: 2})
    assert [b["group_id_candidate"] for b in pred_self["boxes"]] == [None, None]
    assert all(b["identity_collision"] is True for b in pred_self["boxes"])
    assert pred_self["boxes"][0]["occluded_by"] == "unknown"


def test_predict_ambiguous_overlap_outputs_unknown_not_guess() -> None:
    a = [0, 300, 300, 800]
    b = [200, 300, 500, 805]  # bottom diff 5 < 2% * 1000 -> direction ambiguous
    boxes = [{"bbox": a, "score": None}, {"bbox": b, "score": None}]
    pred = smart.predict_frame_attributes(3, 1000, 1000, boxes, _tracking(), {})
    assert all(p["visibility"] == "unknown" for p in pred["boxes"])
    assert all(p["occluded_by"] == "unknown" for p in pred["boxes"])
    assert all(p["ambiguous_overlap"] is True for p in pred["boxes"])
    assert pred["image_occlusion_level"] == "unknown"


def test_predict_collision_of_track_identity_clears_both() -> None:
    a = [0, 100, 200, 400]
    b = [600, 100, 800, 400]
    tracking = _tracking(
        "eating",
        frames={10: [{"track_id": 1, "bbox": a, "confidence": 0.8}, {"track_id": 2, "bbox": b, "confidence": 0.8}]},
    )
    boxes = [{"bbox": a, "score": None}, {"bbox": b, "score": None}]
    pred = smart.predict_frame_attributes(10, 1000, 1000, boxes, tracking, {1: 2, 2: 2})
    for box in pred["boxes"]:
        assert box["group_id_candidate"] is None
        assert box["identity_collision"] is True
        assert box["group_id_candidate_before_collision"] == 2
    payload = smart.build_native_from_predictions("frame.png", 1000, 1000, pred)
    assert [s["group_id"] for s in payload["shapes"]] == [None, None]


def test_occluded_by_resolution_multi_and_invalid() -> None:
    assert smart._resolve_occluded_by([], [1, 2], 1) is None
    assert smart._resolve_occluded_by([1, 2], [1, 2, 3], 1) == ["cat_02", "cat_03"]
    assert smart._resolve_occluded_by([1], [1, 2], None) == "cat_02"
    assert smart._resolve_occluded_by([1], [1, 2], 2) == "unknown"  # self
    assert smart._resolve_occluded_by([1, 2], [1, None, 3], 1) == "unknown"  # missing identity
    assert smart.occluded_by_flags_from_value(None) == ["occluded_by_none"]
    assert smart.occluded_by_flags_from_value("unknown") == ["occluded_by_unknown"]
    assert smart.occluded_by_flags_from_value(["cat_01", "other"]) == ["occluded_by_cat_01", "occluded_by_other"]
    with pytest.raises(smart.SmartPreannotationError):
        smart.occluded_by_flags_from_value(["cat_01", "unknown"])


def test_build_native_from_predictions_pending_and_flag_invariants() -> None:
    behind = [150, 300, 350, 800]
    front = [100, 500, 400, 900]
    tracking = _tracking(
        frames={
            7: [{"track_id": 10, "bbox": behind, "confidence": 0.8}, {"track_id": 20, "bbox": front, "confidence": 0.9}]
        }
    )
    pred = smart.predict_frame_attributes(
        7, 1000, 1000, [{"bbox": behind, "score": 0.81}, {"bbox": front, "score": 0.72}], tracking, {10: 1, 20: 2}
    )
    payload = smart.build_native_from_predictions("frame.png", 1000, 1000, pred)
    assert payload["version"] == "4.3.5"
    assert payload["checked"] is False
    assert payload["flags"] == _top_flags("occlusion_high")
    assert [s["group_id"] for s in payload["shapes"]] == [1, 2]
    assert all(s["review_status"] == "pending" for s in payload["shapes"])
    assert payload["shapes"][0]["flags"] == _flags("visibility_heavy", "occluded_by_cat_02")
    assert payload["shapes"][1]["flags"] == _flags("visibility_visible", "occluded_by_none")
    for shape in payload["shapes"]:
        assert set(shape["flags"]) == set(LABEL_FLAG_KEYS)
        assert sum(shape["flags"][k] for k in smart.VISIBILITY_FLAG_KEYS) == 1
        assert sum(shape["flags"][k] for k in smart.OCCLUDED_BY_FLAG_KEYS) >= 1
        if shape["flags"]["occluded_by_none"] or shape["flags"]["occluded_by_unknown"]:
            assert sum(shape["flags"][k] for k in smart.OCCLUDED_BY_FLAG_KEYS) == 1


# ---------------------------------------------------------------------------
# 人工锚点：验证帧严格排除
# ---------------------------------------------------------------------------
def test_anchor_map_excludes_validation_frames(tmp_path: Path) -> None:
    batch = tmp_path / "batch"
    for key in ["Multiple_cats", "partially_blocked", "eating"]:
        (batch / key / "images").mkdir(parents=True)
    bbox = [100.0, 200.0, 300.0, 500.0]
    det = [{"track_id": 5, "bbox": bbox, "confidence": 0.9}]
    for fi, gid in [(20, 2), (88, 1)]:
        data = _frame_json([_shape(0, group_id=gid, flags=_flags("visibility_visible", "occluded_by_none"), bbox=bbox)])
        (batch / "Multiple_cats" / "images" / f"Multiple_cats_frame_{fi:06d}.json").write_text(
            json.dumps(data), encoding="utf-8"
        )
    tracking = _tracking("Multiple_cats", {20: det, 88: det})
    trackings = {
        "Multiple_cats": tracking,
        "partially_blocked": _tracking("partially_blocked", {}),
        "eating": _tracking("eating", {}),
    }
    anchors = smart.build_anchor_map(batch, trackings, excluded_frames={"Multiple_cats": {88}})
    multiple = anchors["Multiple_cats"]
    assert multiple["track_to_group_id"] == {5: 2}
    assert multiple["anchor_frames"] == [20]
    assert all(rec["frame_index"] == 20 for rec in multiple["anchor_samples"])


# ---------------------------------------------------------------------------
# 部分人工标注保护合并
# ---------------------------------------------------------------------------
def _partial_source_frame() -> dict[str, Any]:
    return _frame_json(
        [
            _shape(
                0,
                group_id=3,
                flags=_flags("visibility_partial", "occluded_by_cat_01", "occluded_by_cat_02"),
                bbox=[100.0, 100.0, 400.0, 500.0],
                score=0.59,
                description="人工备注",
                attributes={"human_note": "keep"},
            ),
            _shape(1, bbox=[50.0, 200.0, 600.0, 900.0], score=None),
        ],
        top_flags=_top_flags("occlusion_medium"),
        checked=True,
    )


def test_merge_partial_preserves_human_fields_and_only_fills_missing() -> None:
    source = _partial_source_frame()
    predictions = {
        "image_occlusion_level": "high",
        "boxes": [
            {  # 与人工完全冲突的候选，必须被忽略
                "index": 0,
                "group_id_candidate": 1,
                "visibility": "visible",
                "occluded_by": "cat_01",
                "occluder_indices": [1],
            },
            {
                "index": 1,
                "group_id_candidate": 1,
                "visibility": "partial",
                "occluded_by": "cat_03",
                "occluder_indices": [0],
            },
        ],
    }
    merged, sources = smart.merge_partial_frame(source, predictions)
    # 人工 shape0 全部字段/bbox 原样保留
    assert merged["shapes"][0]["points"] == source["shapes"][0]["points"]
    assert merged["shapes"][0]["group_id"] == 3
    assert merged["shapes"][0]["flags"] == _flags("visibility_partial", "occluded_by_cat_01", "occluded_by_cat_02")
    assert merged["shapes"][0]["description"] == "人工备注"
    assert merged["shapes"][0]["attributes"] == {"human_note": "keep"}
    assert merged["shapes"][0]["score"] == 0.59
    # 人工 Image Flags 保留
    assert merged["flags"] == _top_flags("occlusion_medium")
    # 缺失的 shape1 属性用 AI 候选补充；遮挡来源解析到最终身份 cat_03；不自指/不悬空
    assert merged["shapes"][1]["group_id"] == 1
    assert merged["shapes"][1]["flags"] == _flags("visibility_partial", "occluded_by_cat_03")
    assert merged["shapes"][1]["points"] == source["shapes"][1]["points"]
    # 新增 AI 属性 -> 图片未复核
    assert merged["checked"] is False
    assert sources["ai_added"] is True
    assert sources["human_fields_preserved"] is True
    assert sources["frame"]["occlusion_level"] == "human"
    assert sources["frame"]["original_checked"] is True
    assert sources["frame"]["new_checked"] is False
    assert sources["shapes"][0]["sources"] == {"group_id": "human", "visibility": "human", "occluded_by": "human"}
    assert sources["shapes"][1]["sources"] == {
        "group_id": "ai_candidate",
        "visibility": "ai_candidate",
        "occluded_by": "ai_candidate",
    }


def test_merge_partial_preserves_explicit_human_unknown() -> None:
    source = _frame_json(
        [
            _shape(
                0,
                group_id=None,
                flags=_flags("visibility_unknown", "occluded_by_unknown"),
                bbox=[10.0, 10.0, 90.0, 90.0],
            )
        ],
        top_flags=_top_flags("occlusion_medium"),
        checked=True,
    )
    predictions = {
        "image_occlusion_level": "none",
        "boxes": [
            {
                "index": 0,
                "group_id_candidate": 2,
                "visibility": "visible",
                "occluded_by": None,
                "occluder_indices": [],
            }
        ],
    }
    merged, sources = smart.merge_partial_frame(source, predictions)
    # 人工明确选择的 unknown 必须原样保留
    assert merged["shapes"][0]["flags"] == _flags("visibility_unknown", "occluded_by_unknown")
    assert merged["shapes"][0]["group_id"] == 2  # 仅未填写的 group_id 被补充
    assert merged["flags"] == _top_flags("occlusion_medium")
    assert merged["checked"] is False
    assert sources["human_fields_preserved"] is True
    assert sources["shapes"][0]["sources"] == {
        "group_id": "ai_candidate",
        "visibility": "human",
        "occluded_by": "human",
    }


def test_merge_partial_does_not_create_duplicate_group_id() -> None:
    source = _frame_json(
        [
            _shape(0, group_id=1, flags=_flags("visibility_visible", "occluded_by_none")),
            _shape(1),  # 缺失全部属性
        ],
        top_flags=_top_flags("occlusion_none"),
        checked=True,
    )
    predictions = {
        "image_occlusion_level": "none",
        "boxes": [
            {"index": 0, "group_id_candidate": 1, "visibility": "visible", "occluded_by": None, "occluder_indices": []},
            {"index": 1, "group_id_candidate": 1, "visibility": "visible", "occluded_by": None, "occluder_indices": []},
        ],
    }
    merged, sources = smart.merge_partial_frame(source, predictions)
    assert merged["shapes"][0]["group_id"] == 1
    assert merged["shapes"][1]["group_id"] is None  # 与人工已有编号冲突，不重复分配
    assert sources["shapes"][1]["sources"]["group_id"] == "ai_candidate"
    assert sources["human_fields_preserved"] is True


def test_merge_partial_fills_missing_image_flag_but_keeps_unreviewed() -> None:
    source = _frame_json(
        [_shape(0, group_id=1, flags=_flags("visibility_visible", "occluded_by_none"))],
        top_flags=_top_flags(),  # 人工未填 Image Flag
        checked=False,
    )
    predictions = {
        "image_occlusion_level": "low",
        "boxes": [
            {"index": 0, "group_id_candidate": 1, "visibility": "visible", "occluded_by": None, "occluder_indices": []}
        ],
    }
    merged, sources = smart.merge_partial_frame(source, predictions)
    assert merged["flags"] == _top_flags("occlusion_low")
    assert sources["frame"]["occlusion_level"] == "ai_candidate"
    assert merged["checked"] is False
    assert sources["human_fields_preserved"] is True
