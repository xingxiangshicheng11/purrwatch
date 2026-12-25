"""Stage B1.9.1 测试：授权右边界最小修复（f245/f568）与已修复跳过。"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from scripts import run_b19_1_final_propagation as runner


def _shape(bbox: list[float], gid: int) -> dict[str, Any]:
    x1, y1, x2, y2 = bbox
    return {
        "review_status": "pending",
        "label": "cat",
        "score": 0.9,
        "points": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
        "group_id": gid,
        "description": "keep",
        "difficult": False,
        "shape_type": "rectangle",
        "flags": {"visibility_visible": True},
        "attributes": {"note": "keep"},
        "kie_linking": [],
    }


def _native_with_target(*, target_index: int, target_bbox: list[float], target_gid: int) -> dict[str, Any]:
    shapes = [
        _shape([0.0, 100.0, 500.0, 700.0], 1),
        _shape([0.0, 750.0, 450.0, 900.0], 2),
        _shape([0.0, 910.0, 300.0, 1000.0], 3),
    ]
    shapes[target_index] = _shape(target_bbox, target_gid)
    return {
        "version": "4.3.5",
        "flags": {"occlusion_none": True},
        "checked": True,
        "shapes": shapes,
        "imagePath": "frame.png",
        "imageData": None,
        "imageHeight": 1920,
        "imageWidth": 1080,
        "description": "",
    }


def test_authorized_repair_f245_only_changes_right_edge_x() -> None:
    native = _native_with_target(
        target_index=0, target_bbox=[290.0, 182.6930666666664, 1080.9812, 1919.0], target_gid=2
    )
    original = copy.deepcopy(native)
    patched, record = runner._apply_repair(
        native, 245, {"frame_index": 245, "shape_index": 0, "group_id": 2}, width=1080
    )
    assert record is not None
    assert record["changed_json_paths"] == ["shapes[0].points[1][0]", "shapes[0].points[2][0]"]
    assert patched["shapes"][0]["points"][1][0] == 1080.0
    assert patched["shapes"][0]["points"][2][0] == 1080.0
    assert patched["shapes"][0]["points"][1][1] == original["shapes"][0]["points"][1][1]
    assert patched["shapes"][0]["points"][2][1] == original["shapes"][0]["points"][2][1]
    assert patched["shapes"][0]["group_id"] == 2
    assert patched["shapes"][0]["flags"] == original["shapes"][0]["flags"]
    assert patched["shapes"][1] == original["shapes"][1]
    assert patched["shapes"][2] == original["shapes"][2]

    # 已不越界 -> 不产生修复
    fixed, skipped = runner._apply_repair(
        patched, 245, {"frame_index": 245, "shape_index": 0, "group_id": 2}, width=1080
    )
    assert skipped is None and fixed == patched
    # 非目标帧不修复
    other, other_record = runner._apply_repair(
        native, 244, {"frame_index": 245, "shape_index": 0, "group_id": 2}, width=1080
    )
    assert other_record is None and other == native
    # group_id 不符拒绝
    wrong_gid = _native_with_target(target_index=0, target_bbox=[290.0, 182.0, 1081.0, 1919.0], target_gid=1)
    with pytest.raises(RuntimeError, match="group_id"):
        runner._apply_repair(wrong_gid, 245, {"frame_index": 245, "shape_index": 0, "group_id": 2}, width=1080)


def test_authorized_repair_f568_shape2_width_3840() -> None:
    native = _native_with_target(
        target_index=2,
        target_bbox=[1992.9166666666665, 376.3541666666667, 3840.0833333333335, 1386.4104],
        target_gid=5,
    )
    patched, record = runner._apply_repair(
        native, 568, {"frame_index": 568, "shape_index": 2, "group_id": 5}, width=3840
    )
    assert record is not None
    assert record["changed_json_paths"] == ["shapes[2].points[1][0]", "shapes[2].points[2][0]"]
    assert patched["shapes"][2]["points"][1][0] == 3840.0
    assert patched["shapes"][2]["points"][2][0] == 3840.0
    assert patched["shapes"][2]["points"][1][1] == native["shapes"][2]["points"][1][1]
    assert patched["shapes"][2]["points"][2][1] == native["shapes"][2]["points"][2][1]
    assert patched["shapes"][2]["group_id"] == 5
    assert patched["shapes"][2]["flags"] == native["shapes"][2]["flags"]
    assert patched["shapes"][0] == native["shapes"][0]
    assert patched["shapes"][1] == native["shapes"][1]
