"""Stage B1.7.2 测试：三处授权右边界修复（f149/f203/f202）与已修复跳过。"""

from __future__ import annotations

import copy
from typing import Any

import pytest

from scripts import eating_b17_2_final_acceptance as b172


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


def _native_with_right_edge(frame_index: int, x2: float, *, gid: int = 2) -> dict[str, Any]:
    return {
        "version": "4.3.5",
        "flags": {"occlusion_medium": True},
        "checked": True,
        "shapes": [
            _shape([0.0, 380.0, 1250.0, 1240.0], 1),
            _shape([1391.1046692307693, 434.2322, x2, 1163.7885], gid),
            _shape([1056.076, 339.497, 1816.462, 920.0], 3),
        ],
        "imagePath": f"Multiple_cats_are_eating_frame_{frame_index:06d}.png",
        "imageData": None,
        "imageHeight": 1440,
        "imageWidth": 2560,
        "description": "",
    }


def test_b172_repair_fixes_only_existing_right_edge_for_authorized_frames() -> None:
    native = _native_with_right_edge(202, 2560.8019692307694)
    original = copy.deepcopy(native)
    patched, record = b172.apply_authorized_repair_b172(native, 202)
    assert record is not None
    assert record["changed_json_paths"] == ["shapes[1].points[1][0]", "shapes[1].points[2][0]"]
    assert patched["shapes"][1]["points"][1][0] == 2560.0
    assert patched["shapes"][1]["points"][2][0] == 2560.0
    assert patched["shapes"][1]["group_id"] == 2
    assert patched["shapes"][1]["flags"] == original["shapes"][1]["flags"]
    assert patched["shapes"][1]["attributes"] == original["shapes"][1]["attributes"]
    assert patched["shapes"][1]["points"][0] == original["shapes"][1]["points"][0]
    assert patched["shapes"][1]["points"][3] == original["shapes"][1]["points"][3]
    assert patched["shapes"][0] == original["shapes"][0]
    assert patched["shapes"][2] == original["shapes"][2]

    # 已经不再越界：不产生修复记录也不改动
    in_bounds = _native_with_right_edge(202, 2560.0)
    same, skipped = b172.apply_authorized_repair_b172(in_bounds, 202)
    assert skipped is None and same == in_bounds

    # 非授权帧不修复
    other = _native_with_right_edge(204, 2560.8)
    unchanged, none_record = b172.apply_authorized_repair_b172(other, 204)
    assert none_record is None and unchanged == other

    # 授权 shape 的 group_id 不符时拒绝
    with pytest.raises(b172.AcceptanceError, match="group_id"):
        b172.apply_authorized_repair_b172(_native_with_right_edge(203, 2560.2307692307695, gid=3), 203)


def test_b172_repair_fixes_both_reported_old_values() -> None:
    for fi, x2 in (
        (149, 2560.2307692307695),
        (203, 2560.2307692307695),
        (202, 2560.8019692307694),
    ):
        patched, record = b172.apply_authorized_repair_b172(_native_with_right_edge(fi, x2), fi)
        assert record is not None
        assert record["frame_index"] == fi
        assert record["changed_json_paths"] == ["shapes[1].points[1][0]", "shapes[1].points[2][0]"]
        assert patched["shapes"][1]["points"][1][0] == 2560.0
        assert patched["shapes"][1]["points"][2][0] == 2560.0
        assert [c["before"] for c in record["changed_points"]] == [
            [x2, 434.2322],
            [x2, 1163.7885],
        ]
