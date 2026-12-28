"""Stage B1.9：多视频人工关键帧属性传播可复用模块（泛化自 B1.6）。

设计原则：
- 不假设每帧猫数固定；目标/锚点均为任意数量 shape 的列表；
- 不把 ByteTrack track_id 当最终身份；身份来自人工关键帧锚点投票，不可靠保持未填写；
- 禁止同帧重复 Group ID；同帧身份冲突全部降级为 unknown/unfilled；
- 仅在时间距离、bbox IoU、成对相对重叠布局、锚点身份集合一致性均满足时传播属性；
- Visibility/Occluded by 来自人工关键帧，不用 bbox 重叠凭空推断遮挡关系；
- 目标帧存在身份未识别、锚点集合不一致或遮挡引用不可靠时，不传播整帧 Image Flag；
- 人工字段/bbox/显式 unknown 严格保护；AI 候选 checked=false、review_status=pending；
- 保持 B1.6 历史接口/Eating 结果不变；本模块仅新增复用能力。
"""

from __future__ import annotations

import copy
import json
import shutil
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

from scripts.eating_b17_acceptance import CAT_TOKEN_RE, audit_native_frame, sha256_file
from scripts.preannotate_occlusion_frames import IMAGE_FLAG_KEYS, LABEL_FLAG_KEYS, OCCLUSION_STUDY_DIR
from scripts.smart_attribute_preannotate import (
    VideoTracking,
    _iou,
    _match_box_to_track,
    bbox_of_shape,
    classify_frame_state,
    predict_frame_attributes,
)

DEFAULT_MAX_GAP_FRAMES = 35
DEFAULT_MIN_BOX_IOU = 0.50
DEFAULT_MAX_PAIR_OVERLAP_DIFF = 0.35
DEFAULT_MIN_ANCHOR_IOU = 0.45
DEFAULT_MIN_TRACK_IOU = 0.45

VISIBILITY_VALUES = ("visible", "partial", "heavy", "unknown")
OCCLUSION_VALUES = ("none", "low", "medium", "high", "unknown")
VIS_FLAG_KEYS = tuple(key for key in LABEL_FLAG_KEYS if key.startswith("visibility_"))
OCC_FLAG_KEYS = tuple(key for key in LABEL_FLAG_KEYS if key.startswith("occluded_by_"))
HARD_ISSUE_KINDS = {
    "bbox_out_of_bounds",
    "duplicate_group_id",
    "self_occluded_by",
    "dangling_occluded_by",
    "illegal_multi_occluded_by",
    "invalid_visibility_multiple",
    "invalid_shape_flag_keys",
    "invalid_shape_flag_type",
    "invalid_shape_flags",
    "invalid_image_flags",
    "invalid_image_flag_keys",
    "invalid_image_flag_type",
    "invalid_image_flag_count",
    "invalid_shape_type",
    "invalid_points",
    "invalid_group_id",
    "invalid_occluded_by_token",
    "state_mismatch",
}


class PropagationError(ValueError):
    """输入/保护/输出条件不满足。"""


@dataclass(frozen=True)
class VideoSpec:
    key: str
    metadata_path: Path
    source_dir: Path
    expected_keyframes: tuple[int, ...]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_exclusive(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def ensure_new_dir(path: Path) -> None:
    if path.exists():
        raise PropagationError(f"输出目录已存在，拒绝覆盖: {path}")
    resolved = path.resolve()
    forbidden = [
        OCCLUSION_STUDY_DIR.resolve(),
        (OCCLUSION_STUDY_DIR.parent / "preannotation_batch").resolve(),
        (OCCLUSION_STUDY_DIR.parent / "eating_reviewed_b17_2").resolve(),
    ]
    for protected in forbidden:
        if resolved == protected or protected in resolved.parents:
            raise PropagationError(f"输出目录不能位于受保护目录: {path}")


def load_video_records(spec: VideoSpec) -> tuple[dict[str, Any], dict[int, dict[str, Any]]]:
    """读取 metadata 与全部候选帧原生 JSON（只读）。"""
    metadata = read_json(spec.metadata_path)
    frames = metadata.get("frames")
    if not isinstance(frames, list) or not frames:
        raise PropagationError(f"元数据 frames 缺失: {spec.metadata_path}")
    records: dict[int, dict[str, Any]] = {}
    for frame_meta in frames:
        fi = int(frame_meta["frame_index"])
        filename = frame_meta["filename"]
        stem = Path(filename).stem
        json_path = spec.source_dir / f"{stem}.json"
        png_path = spec.source_dir / filename
        if not json_path.is_file():
            raise PropagationError(f"缺少源标注 JSON: {json_path}")
        data = read_json(json_path)
        records[fi] = {
            "frame_index": fi,
            "filename": filename,
            "json_path": json_path,
            "png_path": png_path,
            "png_exists": png_path.is_file(),
            "data": data,
            "state": classify_frame_state(data)["state"],
        }
    return metadata, records


def shape_flags(shape: dict[str, Any]) -> dict[str, Any]:
    flags = shape.get("flags")
    return flags if isinstance(flags, dict) else {}


def visibility_info(flags: dict[str, Any]) -> dict[str, Any]:
    active = [key.replace("visibility_", "") for key in VIS_FLAG_KEYS if flags.get(key) is True]
    valid = len(active) == 0 or len(active) == 1
    value = active[0] if len(active) == 1 and active[0] in VISIBILITY_VALUES else None
    return {"active": active, "value": value, "filled": len(active) == 1, "valid": valid}


def occluded_by_info(flags: dict[str, Any]) -> dict[str, Any]:
    tokens = sorted(key.replace("occluded_by_", "") for key in OCC_FLAG_KEYS if flags.get(key) is True)
    if not tokens:
        return {"tokens": [], "value": None, "filled": False, "valid": True, "multi_source": False}
    if len(tokens) == 1:
        token = tokens[0]
        ok = token in {"none", "unknown", "other"} or bool(CAT_TOKEN_RE.fullmatch(token))
        value: Any = None if token == "none" else token
        return {"tokens": tokens, "value": value, "filled": True, "valid": ok, "multi_source": False}
    ok = (
        "none" not in tokens
        and "unknown" not in tokens
        and all(token == "other" or bool(CAT_TOKEN_RE.fullmatch(token)) for token in tokens)
    )
    return {"tokens": tokens, "value": tokens, "filled": True, "valid": ok, "multi_source": True}


def image_flag_info(flags: dict[str, Any] | None) -> dict[str, Any]:
    flags = flags if isinstance(flags, dict) else {}
    active_full = [key for key in IMAGE_FLAG_KEYS if flags.get(key) is True]
    active = [key.replace("occlusion_", "") for key in active_full]
    value = active[0] if len(active) == 1 and active[0] in OCCLUSION_VALUES else None
    keys_valid = (
        isinstance(flags, dict)
        and set(flags.keys()) == set(IMAGE_FLAG_KEYS)
        and all(isinstance(flags.get(key), bool) for key in IMAGE_FLAG_KEYS)
    )
    return {"active": active, "value": value, "filled": len(active) == 1, "valid": keys_valid}


def frame_attr_record(data: dict[str, Any]) -> dict[str, Any]:
    shapes: list[dict[str, Any]] = []
    for index, shape in enumerate(data.get("shapes") or []):
        flags = shape_flags(shape)
        gid = shape.get("group_id")
        gid_filled = isinstance(gid, int) and not isinstance(gid, bool) and gid >= 0
        vis = visibility_info(flags)
        occ = occluded_by_info(flags)
        shapes.append(
            {
                "index": index,
                "bbox": bbox_of_shape(shape),
                "group_id": gid if gid_filled else None,
                "group_id_raw": gid,
                "group_id_filled": gid_filled,
                "flag_keys_valid": set(flags.keys()) == set(LABEL_FLAG_KEYS)
                and all(isinstance(flags.get(key), bool) for key in LABEL_FLAG_KEYS),
                "visibility": vis["value"],
                "visibility_active": vis["active"],
                "visibility_filled": vis["filled"],
                "visibility_valid": vis["valid"],
                "occluded_by": occ["value"],
                "occluded_by_tokens": occ["tokens"],
                "occluded_by_filled": occ["filled"],
                "occluded_by_valid": occ["valid"],
                "occluded_by_multi_source": occ["multi_source"],
            }
        )
    img = image_flag_info(data.get("flags"))
    return {
        "frame_index": None,
        "shapes": shapes,
        "image_flag": img["value"] if img["filled"] else None,
        "image_flag_active": img["active"],
        "image_flag_filled": img["filled"],
        "image_flag_valid": img["valid"],
    }


def frame_shape_attrs_complete(record: dict[str, Any]) -> bool:
    shapes = record["shapes"]
    return bool(shapes) and all(
        shape["group_id_filled"]
        and shape["visibility_filled"]
        and shape["visibility_valid"]
        and shape["occluded_by_filled"]
        and shape["occluded_by_valid"]
        and shape["flag_keys_valid"]
        for shape in shapes
    )


def frame_image_flag_complete(record: dict[str, Any]) -> bool:
    return bool(record["image_flag_valid"] and record["image_flag_filled"] and record["image_flag"] in OCCLUSION_VALUES)


def build_anchor_track_map(
    attr_records: dict[int, dict[str, Any]],
    anchor_frames: Sequence[int],
    tracking: VideoTracking,
    *,
    min_iou: float = DEFAULT_MIN_ANCHOR_IOU,
) -> dict[str, Any]:
    votes: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    records: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    anchor_frames_used: set[int] = set()
    for fi in sorted(anchor_frames):
        rec = attr_records.get(fi)
        if rec is None:
            continue
        dets = tracking.frames.get(fi, [])
        for shape in rec["shapes"]:
            gid = shape["group_id"]
            if not shape["group_id_filled"] or gid is None:
                unmatched.append(
                    {"frame_index": fi, "shape_index": shape["index"], "reason": "anchor_missing_group_id"}
                )
                continue
            tid, overlap = _match_box_to_track(shape["bbox"], dets, min_iou=min_iou)
            if tid is None:
                unmatched.append(
                    {
                        "frame_index": fi,
                        "shape_index": shape["index"],
                        "group_id": gid,
                        "best_iou": None if overlap is None else round(float(overlap), 4),
                        "reason": "track_match_below_threshold_or_ambiguous",
                    }
                )
                continue
            votes[int(tid)][int(gid)] += 1
            anchor_frames_used.add(fi)
            records.append(
                {
                    "frame_index": fi,
                    "shape_index": shape["index"],
                    "group_id": int(gid),
                    "track_id": int(tid),
                    "iou": round(float(overlap or 0.0), 4),
                }
            )
    track_to_gid: dict[int, int] = {}
    ambiguous: dict[int, dict[int, int]] = {}
    conflicts: list[dict[str, Any]] = []
    for tid, gvotes in votes.items():
        items = sorted(gvotes.items(), key=lambda kv: (-kv[1], kv[0]))
        if len(items) == 1 or items[0][1] > items[1][1]:
            track_to_gid[int(tid)] = int(items[0][0])
        else:
            ambiguous[int(tid)] = {int(g): int(c) for g, c in gvotes.items()}
        if len(gvotes) > 1:
            conflicts.append({"track_id": int(tid), "votes": {str(g): int(c) for g, c in sorted(gvotes.items())}})
    return {
        "track_to_group_id": track_to_gid,
        "ambiguous_tracks": {str(k): {str(g): c for g, c in v.items()} for k, v in ambiguous.items()},
        "conflicting_track_votes": conflicts,
        "votes": {str(tid): {str(g): c for g, c in gvotes.items()} for tid, gvotes in votes.items()},
        "anchor_records": records,
        "anchor_frames_used": sorted(anchor_frames_used),
        "unmatched_anchor_shapes": unmatched,
    }


def strict_audit_keyframes(
    spec: VideoSpec,
    metadata: dict[str, Any],
    records: dict[int, dict[str, Any]],
    tracking: VideoTracking,
) -> dict[str, Any]:
    """按 B1.7.2 严格口径审计人工关键帧并检查跨帧身份一致性提示。"""
    width, height = int(metadata["width"]), int(metadata["height"])
    expected = sorted(int(fi) for fi in spec.expected_keyframes)
    present = sorted(fi for fi in expected if fi in records)
    missing_frames = sorted(set(expected) - set(present))
    keyframe_audits: list[dict[str, Any]] = []
    hard_issues: list[dict[str, Any]] = []
    missing_fields: list[dict[str, Any]] = []
    bbox_oob: list[dict[str, Any]] = []
    not_reviewed: list[int] = []
    image_flag_missing_or_invalid: list[int] = []
    for fi in present:
        audit = audit_native_frame(fi, records[fi]["data"], width=width, height=height)
        audit["keyframe"] = True
        if audit["state"] != "reviewed":
            not_reviewed.append(fi)
        if len(audit.get("image_flag_active") or []) != 1:
            image_flag_missing_or_invalid.append(fi)
        keyframe_audits.append(audit)
        for issue in audit["issues"]:
            item = {"frame_index": fi, **issue}
            if issue["kind"] in HARD_ISSUE_KINDS:
                hard_issues.append(item)
        for field in audit["missing_fields"]:
            missing_fields.append(field)
        for oob in audit["bbox_oob"]:
            if oob.get("frame_index") != fi:
                oob = {"frame_index": fi, **oob}
            bbox_oob.append(oob)
    # 非关键帧但已有人工内容的异常帧（不静默忽略）
    extras: list[dict[str, Any]] = []
    for fi in sorted(records):
        if fi in set(expected):
            continue
        state = records[fi]["state"]
        if state != "unannotated":
            extras.append(
                {
                    "frame_index": fi,
                    "state": state,
                    "checked": records[fi]["data"].get("checked"),
                    "shape_count": len(records[fi]["data"].get("shapes") or []),
                }
            )
    # 跨帧身份一致性：使用跟踪锚点投票作提示（track fragmentation/ID reuse 可能导致冲突，不自动改标签）
    attr_records = {fi: frame_attr_record(records[fi]["data"]) for fi in present}
    anchor_map = build_anchor_track_map(attr_records, present, tracking)
    identity_consistency = {
        "track_to_group_id": anchor_map["track_to_group_id"],
        "ambiguous_tracks": anchor_map["ambiguous_tracks"],
        "conflicting_track_votes": anchor_map["conflicting_track_votes"],
        "unmatched_anchor_shapes": anchor_map["unmatched_anchor_shapes"],
        "consistent": not anchor_map["conflicting_track_votes"] and not anchor_map["ambiguous_tracks"],
        "note": "跟踪 track_id 会 fragmentation/合并/复用；冲突仅作人工复核提示，不直接作为改写标签依据。",
    }
    blocking_reasons: list[str] = []
    if missing_frames:
        blocking_reasons.append(f"缺少预期关键帧: {missing_frames}")
    if not_reviewed:
        blocking_reasons.append(f"关键帧未达到严格 reviewed（checked=true 不足以通过）: {not_reviewed}")
    if missing_fields:
        blocking_reasons.append(f"关键帧缺失属性 {len(missing_fields)} 项")
    if image_flag_missing_or_invalid:
        blocking_reasons.append(f"关键帧 Image Flags 未填写/非法: {image_flag_missing_or_invalid}")
    if bbox_oob:
        blocking_reasons.append(f"关键帧 bbox 越界 {len(bbox_oob)} 处")
    if hard_issues:
        blocking_reasons.append(f"关键帧硬性问题 {len(hard_issues)} 项")
    if not identity_consistency["consistent"]:
        blocking_reasons.append("跨帧身份一致性提示存在跟踪锚点冲突，需人工确认")
    state_counts = Counter(audit["state"] for audit in keyframe_audits)
    return {
        "video_key": spec.key,
        "expected_keyframes": expected,
        "present_keyframes": present,
        "missing_keyframes": missing_frames,
        "state_counts": dict(state_counts),
        "reviewed_keyframes": [audit["frame_index"] for audit in keyframe_audits if audit["reviewed"]],
        "not_reviewed_keyframes": not_reviewed,
        "image_flag_missing_or_invalid_frames": image_flag_missing_or_invalid,
        "hard_issue_count": len(hard_issues),
        "hard_issues": hard_issues,
        "missing_fields_count": len(missing_fields),
        "missing_fields": missing_fields,
        "bbox_oob_count": len(bbox_oob),
        "bbox_oob": bbox_oob,
        "extra_non_keyframe_annotated": extras,
        "identity_consistency": identity_consistency,
        "accepted": not blocking_reasons,
        "blocking_reasons": blocking_reasons,
        "per_keyframe": keyframe_audits,
    }


def predict_identities(
    frame_index: int,
    boxes: Sequence[dict[str, Any]],
    tracking: VideoTracking,
    track_to_gid: dict[int, int],
    *,
    prefilled_gids: Sequence[int | None] | None = None,
    min_track_iou: float = DEFAULT_MIN_TRACK_IOU,
) -> list[dict[str, Any]]:
    dets = tracking.frames.get(frame_index, [])
    results: list[dict[str, Any]] = []
    used_human: set[int] = set()
    raw_candidates: list[int | None] = []
    for index, box in enumerate(boxes):
        tid, overlap = _match_box_to_track(box["bbox"], dets, min_iou=min_track_iou)
        gid = track_to_gid.get(int(tid)) if tid is not None else None
        prefilled = prefilled_gids[index] if prefilled_gids is not None and index < len(prefilled_gids) else None
        if isinstance(prefilled, int) and not isinstance(prefilled, bool):
            used_human.add(prefilled)
            raw_candidates.append(prefilled)
        else:
            raw_candidates.append(gid)
        results.append(
            {
                "index": index,
                "track_id": int(tid) if tid is not None else None,
                "track_match_iou": None if overlap is None else round(float(overlap), 4),
                "group_id_candidate_raw": gid,
                "prefilled_human_gid": prefilled
                if isinstance(prefilled, int) and not isinstance(prefilled, bool)
                else None,
                "identity_collision": False,
                "group_id": None,
                "identity_reason": None,
            }
        )
    candidate_counts: dict[int, int] = Counter()
    for gid in raw_candidates:
        if isinstance(gid, int) and not isinstance(gid, bool):
            candidate_counts[gid] += 1
    for index, result in enumerate(results):
        if result["prefilled_human_gid"] is not None:
            result["group_id"] = result["prefilled_human_gid"]
            result["identity_reason"] = "human_prefilled_preserved"
            continue
        gid = raw_candidates[index]
        if gid is None:
            result["identity_reason"] = "no_anchor_track_match"
        elif candidate_counts.get(gid, 0) > 1 or gid in used_human:
            result["identity_collision"] = True
            result["identity_reason"] = "same_frame_identity_collision_or_duplicate"
        else:
            result["group_id"] = gid
            result["identity_reason"] = "anchor_track_vote"
    return results


def _overlap_fraction(a: Sequence[float], b: Sequence[float]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    if x2 <= x1 or y2 <= y1:
        return 0.0
    inter = (x2 - x1) * (y2 - y1)
    amin = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return inter / amin if amin > 0 else 0.0


def select_propagation_anchor(
    target_frame: int,
    target_boxes: Sequence[dict[str, Any]],
    final_gids: Sequence[int | None],
    anchors_data: dict[int, dict[str, Any]],
    *,
    max_gap: int = DEFAULT_MAX_GAP_FRAMES,
    min_box_iou: float = DEFAULT_MIN_BOX_IOU,
    max_pair_diff: float = DEFAULT_MAX_PAIR_OVERLAP_DIFF,
    require_all_target_known: bool = True,
    require_equal_gid_sets: bool = True,
) -> tuple[int | None, dict[str, Any]]:
    evidence: dict[str, Any] = {
        "selected_anchor_frame": None,
        "gap_frames": None,
        "reason": None,
        "box_ious": {},
        "pair_diff": None,
        "tried": [],
    }
    n = len(target_boxes)
    if n == 0:
        evidence["reason"] = "no_target_boxes"
        return None, evidence
    if require_all_target_known and any(gid is None for gid in final_gids):
        evidence["reason"] = "target_identity_incomplete"
        return None, evidence
    known_gids = [gid for gid in final_gids if isinstance(gid, int) and not isinstance(gid, bool)]
    if len(set(known_gids)) != len(known_gids):
        evidence["reason"] = "target_duplicate_group_id"
        return None, evidence
    if not known_gids:
        evidence["reason"] = "no_known_target_identity"
        return None, evidence
    gid_to_idx = {
        int(gid): idx for idx, gid in enumerate(final_gids) if isinstance(gid, int) and not isinstance(gid, bool)
    }
    target_gid_set = set(gid_to_idx)
    candidates = sorted(anchors_data, key=lambda frame: (abs(int(frame) - target_frame), int(frame)))
    any_within_gap = False
    for anchor_frame_raw in candidates:
        anchor_frame = int(anchor_frame_raw)
        gap = abs(anchor_frame - target_frame)
        if gap > max_gap:
            continue
        any_within_gap = True
        anchor = anchors_data[anchor_frame_raw]
        anchor_shapes = anchor["shapes"]
        anchor_gids = [shape["group_id"] for shape in anchor_shapes]
        anchor_all_known = all(isinstance(gid, int) and not isinstance(gid, bool) for gid in anchor_gids)
        if require_equal_gid_sets and (
            not anchor_all_known or set(anchor_gids) != target_gid_set or len(anchor_gids) != n
        ):
            evidence["tried"].append(
                {
                    "anchor_frame": anchor_frame,
                    "gap_frames": gap,
                    "reason": "anchor_gid_set_mismatch_or_incomplete",
                    "target_gids": sorted(target_gid_set),
                    "anchor_gids": sorted(gid for gid in anchor_gids if isinstance(gid, int)),
                }
            )
            continue
        anchor_by_gid = {
            shape["group_id"]: shape
            for shape in anchor_shapes
            if isinstance(shape["group_id"], int) and not isinstance(shape["group_id"], bool)
        }
        box_ious: dict[str, float] = {}
        layout_ok = True
        reason = "ok"
        for gid, target_idx in sorted(gid_to_idx.items()):
            if gid not in anchor_by_gid:
                layout_ok = False
                reason = f"anchor_missing_gid_{gid}"
                break
            ov = _iou(target_boxes[target_idx]["bbox"], anchor_by_gid[gid]["bbox"])
            box_ious[str(gid)] = round(ov, 4)
            if ov < min_box_iou:
                layout_ok = False
                reason = f"box_iou_below_threshold_gid_{gid}"
                break
        if layout_ok:
            gids = sorted(gid_to_idx)
            max_diff = 0.0
            for ai in range(len(gids)):
                for bi in range(ai + 1, len(gids)):
                    ga, gb = gids[ai], gids[bi]
                    ft = _overlap_fraction(target_boxes[gid_to_idx[ga]]["bbox"], target_boxes[gid_to_idx[gb]]["bbox"])
                    fa = _overlap_fraction(anchor_by_gid[ga]["bbox"], anchor_by_gid[gb]["bbox"])
                    diff = abs(ft - fa)
                    max_diff = max(max_diff, diff)
                    if diff > max_pair_diff:
                        layout_ok = False
                        reason = f"overlap_geometry_changed_gids_{ga}_{gb}"
                        break
                if not layout_ok:
                    break
            if layout_ok:
                evidence.update(
                    {
                        "selected_anchor_frame": anchor_frame,
                        "gap_frames": gap,
                        "reason": "ok",
                        "box_ious": box_ious,
                        "pair_diff": round(max_diff, 4),
                    }
                )
                return anchor_frame, evidence
        evidence["tried"].append(
            {"anchor_frame": anchor_frame, "gap_frames": gap, "reason": reason, "box_ious": box_ious}
        )
    if not any_within_gap:
        evidence["reason"] = f"no_anchor_within_max_gap_{max_gap}"
    elif evidence["tried"]:
        evidence["reason"] = str(evidence["tried"][0]["reason"])
    else:
        evidence["reason"] = "no_usable_anchor"
    return None, evidence


def occluder_references_valid(occluded_by: Any, final_gids: Sequence[int | None], own_gid: int | None) -> bool:
    if occluded_by is None or occluded_by == "unknown":
        return True
    values = occluded_by if isinstance(occluded_by, list) else [occluded_by]
    present = {gid for gid in final_gids if isinstance(gid, int) and not isinstance(gid, bool)}
    for item in values:
        if item == "other":
            continue
        if not isinstance(item, str) or not CAT_TOKEN_RE.fullmatch(item):
            return False
        target = int(item[4:])
        if own_gid is not None and target == own_gid:
            return False
        if target not in present:
            return False
    return True


def propagate_frame_attributes(
    frame_index: int,
    target_boxes: Sequence[dict[str, Any]],
    tracking: VideoTracking,
    track_to_gid: dict[int, int],
    anchors_data: dict[int, dict[str, Any]],
    *,
    prefilled_gids: Sequence[int | None] | None = None,
    max_gap: int = DEFAULT_MAX_GAP_FRAMES,
    min_box_iou: float = DEFAULT_MIN_BOX_IOU,
    max_pair_diff: float = DEFAULT_MAX_PAIR_OVERLAP_DIFF,
    min_track_iou: float = DEFAULT_MIN_TRACK_IOU,
) -> dict[str, Any]:
    identities = predict_identities(
        frame_index,
        target_boxes,
        tracking,
        track_to_gid,
        prefilled_gids=prefilled_gids,
        min_track_iou=min_track_iou,
    )
    final_gids = [item["group_id"] for item in identities]
    anchor_frame, anchor_evidence = select_propagation_anchor(
        frame_index,
        target_boxes,
        final_gids,
        anchors_data,
        max_gap=max_gap,
        min_box_iou=min_box_iou,
        max_pair_diff=max_pair_diff,
    )
    anchor_shapes: dict[int, dict[str, Any]] = {}
    anchor_image_flag: str | None = None
    if anchor_frame is not None:
        anchor = anchors_data[anchor_frame]
        anchor_image_flag = anchor.get("image_flag") if frame_image_flag_complete(anchor) else None
        anchor_shapes = {
            shape["group_id"]: shape
            for shape in anchor["shapes"]
            if isinstance(shape["group_id"], int) and not isinstance(shape["group_id"], bool)
        }
    all_known = bool(identities) and all(gid is not None for gid in final_gids)
    unique_known = len([gid for gid in final_gids if gid is not None]) == len(
        set(gid for gid in final_gids if gid is not None)
    )
    boxes_out: list[dict[str, Any]] = []
    for identity in identities:
        gid = identity["group_id"]
        result: dict[str, Any] = {
            **identity,
            "visibility_propagated": False,
            "visibility_candidate": None,
            "visibility_reason": anchor_evidence["reason"],
            "occluded_by_propagated": False,
            "occluded_by_candidate": None,
            "occluded_by_reason": anchor_evidence["reason"],
        }
        if gid is None:
            result["visibility_reason"] = f"identity_unknown:{identity['identity_reason']}"
            result["occluded_by_reason"] = f"identity_unknown:{identity['identity_reason']}"
        elif anchor_frame is not None and gid in anchor_shapes:
            anchor_shape = anchor_shapes[gid]
            if anchor_shape["visibility_filled"] and anchor_shape["visibility_valid"] and anchor_shape["visibility"]:
                result["visibility_propagated"] = True
                result["visibility_candidate"] = anchor_shape["visibility"]
                result["visibility_reason"] = "propagated_from_keyframe"
            else:
                result["visibility_reason"] = "anchor_visibility_missing_or_invalid"
            anchor_occ = anchor_shape["occluded_by"]
            if (
                anchor_shape["occluded_by_filled"]
                and anchor_shape["occluded_by_valid"]
                and occluder_references_valid(anchor_occ, final_gids, gid)
            ):
                result["occluded_by_propagated"] = True
                result["occluded_by_candidate"] = anchor_occ
                result["occluded_by_reason"] = "propagated_from_keyframe"
            elif not anchor_shape["occluded_by_valid"]:
                result["occluded_by_reason"] = "anchor_occluded_by_invalid"
            else:
                result["occluded_by_reason"] = "anchor_occluder_identity_unavailable_or_self_ref"
        elif anchor_frame is None:
            result["visibility_reason"] = anchor_evidence["reason"]
            result["occluded_by_reason"] = anchor_evidence["reason"]
        boxes_out.append(result)
    image_flag_propagated = False
    image_flag_candidate = None
    if anchor_frame is None:
        image_flag_reason = anchor_evidence["reason"]
    elif not all_known or not unique_known:
        image_flag_reason = "target_identity_incomplete_or_collision_blocks_image_flag"
    elif anchor_image_flag is None:
        image_flag_reason = "anchor_image_flag_not_filled"
    else:
        image_flag_propagated = True
        image_flag_candidate = anchor_image_flag
        image_flag_reason = "propagated_from_keyframe"
    return {
        "frame_index": frame_index,
        "anchor_frame": anchor_frame,
        "anchor_evidence": anchor_evidence,
        "final_gids": final_gids,
        "target_all_identities_known": all_known,
        "boxes": boxes_out,
        "image_flag_propagated": image_flag_propagated,
        "image_flag_candidate": image_flag_candidate,
        "image_flag_reason": image_flag_reason,
    }


def _snapshot(data: dict[str, Any]) -> dict[str, Any]:
    shapes = []
    for shape in data.get("shapes") or []:
        flags = shape_flags(shape)
        vis = [key for key in VIS_FLAG_KEYS if flags.get(key) is True]
        occ = [key for key in OCC_FLAG_KEYS if flags.get(key) is True]
        gid = shape.get("group_id")
        shapes.append(
            {
                "points": copy.deepcopy(shape.get("points")),
                "score": shape.get("score"),
                "group_id": gid if isinstance(gid, int) and not isinstance(gid, bool) else None,
                "visibility_active": vis,
                "occluded_by_active": occ,
                "description": shape.get("description"),
                "difficult": shape.get("difficult"),
                "attributes": copy.deepcopy(shape.get("attributes")),
                "shape_type": shape.get("shape_type"),
                "label": shape.get("label"),
                "review_status": shape.get("review_status"),
            }
        )
    top = data.get("flags") or {}
    image_active = [key for key in IMAGE_FLAG_KEYS if top.get(key) is True]
    return {
        "shapes": shapes,
        "image_active": image_active if len(image_active) == 1 else (image_active or None),
        "description": data.get("description"),
        "version": data.get("version"),
        "imagePath": data.get("imagePath"),
        "imageWidth": data.get("imageWidth"),
        "imageHeight": data.get("imageHeight"),
        "shape_count": len(shapes),
    }


def merge_candidate_frame(source: dict[str, Any], propagated: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """受保护合并：只填缺失字段；人工字段/bbox/显式 unknown 原样保留。"""
    merged = copy.deepcopy(source)
    shapes = merged.get("shapes") or []
    pred_boxes = propagated.get("boxes") or []
    if len(shapes) != len(pred_boxes):
        raise PropagationError("传播结果与目标 shape 数量不一致")
    before = _snapshot(source)
    shape_sources: list[dict[str, Any]] = []
    ai_added = False
    used_gids: set[int] = {
        shape.get("group_id")
        for shape in shapes
        if isinstance(shape.get("group_id"), int) and not isinstance(shape.get("group_id"), bool)
    }
    final_gids: list[int | None] = [
        shape.get("group_id")
        if isinstance(shape.get("group_id"), int) and not isinstance(shape.get("group_id"), bool)
        else None
        for shape in shapes
    ]
    # 先确定每个 shape 的最终 group_id（人工优先；AI 仅在没有冲突时补缺失）
    for idx, shape in enumerate(shapes):
        if final_gids[idx] is not None:
            continue
        candidate = propagated.get("final_gids", [None] * len(shapes))[idx]
        result = pred_boxes[idx]
        if (
            isinstance(candidate, int)
            and not isinstance(candidate, bool)
            and candidate not in used_gids
            and not result.get("identity_collision")
        ):
            shape["group_id"] = candidate
            final_gids[idx] = candidate
            used_gids.add(candidate)
    for idx, shape in enumerate(shapes):
        original_shape = source["shapes"][idx]
        original_flags = dict(shape_flags(original_shape))
        flags = dict(shape_flags(shape))
        for key in LABEL_FLAG_KEYS:
            flags.setdefault(key, False)
        result = pred_boxes[idx]
        src_rec: dict[str, Any] = {
            "index": idx,
            "sources": {},
            "propagated_values": {},
            "reasons": {},
            "anchor_frame": propagated.get("anchor_frame"),
            "gap_frames": propagated.get("anchor_evidence", {}).get("gap_frames"),
            "bbox": bbox_of_shape(original_shape),
        }
        shape_ai_added = False
        orig_gid = original_shape.get("group_id")
        if isinstance(orig_gid, int) and not isinstance(orig_gid, bool):
            src_rec["sources"]["group_id"] = "human"
        elif final_gids[idx] is not None:
            src_rec["sources"]["group_id"] = "ai_candidate"
            src_rec["propagated_values"]["group_id"] = f"cat_{final_gids[idx]:02d}"
            src_rec["reasons"]["group_id"] = result.get("identity_reason")
            ai_added = True
            shape_ai_added = True
        else:
            src_rec["sources"]["group_id"] = "unfilled"
            src_rec["reasons"]["group_id"] = result.get("identity_reason")
        human_vis_active = [key for key in VIS_FLAG_KEYS if original_flags.get(key) is True]
        if human_vis_active:
            src_rec["sources"]["visibility"] = "human"
        elif result.get("visibility_propagated") and result.get("visibility_candidate") in VISIBILITY_VALUES:
            vis_value = result["visibility_candidate"]
            for key in VIS_FLAG_KEYS:
                flags[key] = False
            flags[f"visibility_{vis_value}"] = True
            src_rec["sources"]["visibility"] = "ai_candidate"
            src_rec["propagated_values"]["visibility"] = vis_value
            src_rec["reasons"]["visibility"] = result.get("visibility_reason")
            ai_added = True
            shape_ai_added = True
        else:
            src_rec["sources"]["visibility"] = "unfilled"
            src_rec["reasons"]["visibility"] = result.get("visibility_reason")
        human_occ_active = [key for key in OCC_FLAG_KEYS if original_flags.get(key) is True]
        if human_occ_active:
            src_rec["sources"]["occluded_by"] = "human"
        elif result.get("occluded_by_propagated"):
            occ_value = result.get("occluded_by_candidate")
            info_from_value = _occluded_by_tokens_from_value(occ_value)
            if info_from_value is not None and occluder_references_valid(occ_value, final_gids, final_gids[idx]):
                for key in OCC_FLAG_KEYS:
                    flags[key] = False
                for token in info_from_value:
                    flags[f"occluded_by_{token}"] = True
                src_rec["sources"]["occluded_by"] = "ai_candidate"
                src_rec["propagated_values"]["occluded_by"] = occ_value
                src_rec["reasons"]["occluded_by"] = result.get("occluded_by_reason")
                ai_added = True
                shape_ai_added = True
            else:
                src_rec["sources"]["occluded_by"] = "unfilled"
                src_rec["reasons"]["occluded_by"] = "occluder_reference_invalid"
        else:
            src_rec["sources"]["occluded_by"] = "unfilled"
            src_rec["reasons"]["occluded_by"] = result.get("occluded_by_reason")
        shape["flags"] = flags
        if shape_ai_added:
            if shape.get("review_status") not in (None, "pending"):
                raise PropagationError(
                    f"shape[{idx}] 原 review_status={shape.get('review_status')!r} 非 pending，拒绝写入 AI 属性"
                )
            shape["review_status"] = "pending"
        else:
            shape["review_status"] = shape.get("review_status", "pending")
        shape_sources.append(src_rec)
    top_flags = dict(merged.get("flags") or {key: False for key in IMAGE_FLAG_KEYS})
    for key in IMAGE_FLAG_KEYS:
        top_flags.setdefault(key, False)
    human_image_active = [key for key in IMAGE_FLAG_KEYS if (source.get("flags") or {}).get(key) is True]
    frame_source: dict[str, Any] = {"original_checked": source.get("checked")}
    if human_image_active:
        frame_source["occlusion_level"] = "human"
    elif propagated.get("image_flag_propagated") and propagated.get("image_flag_candidate") in OCCLUSION_VALUES:
        image_value = propagated["image_flag_candidate"]
        for key in IMAGE_FLAG_KEYS:
            top_flags[key] = False
        top_flags[f"occlusion_{image_value}"] = True
        frame_source["occlusion_level"] = "ai_candidate"
        frame_source["occlusion_level_candidate"] = image_value
        ai_added = True
    else:
        frame_source["occlusion_level"] = "unfilled"
        frame_source["occlusion_level_reason"] = propagated.get("image_flag_reason")
    merged["flags"] = top_flags
    merged["checked"] = False
    frame_source["new_checked"] = False
    sources = {
        "frame": frame_source,
        "shapes": shape_sources,
        "anchor_frame": propagated.get("anchor_frame"),
        "anchor_evidence": propagated.get("anchor_evidence"),
        "ai_added": ai_added,
        "human_fields_preserved": True,
    }
    after = _snapshot(merged)
    for idx, (old, new) in enumerate(zip(before["shapes"], after["shapes"])):
        for key in ("points", "score", "description", "difficult", "attributes", "shape_type", "label"):
            if old[key] != new[key]:
                raise PropagationError(f"合并后人工字段 {key} 被改变: shape[{idx}]")
        if old["group_id"] is not None and new["group_id"] != old["group_id"]:
            raise PropagationError(f"合并后人工 group_id 被改变: shape[{idx}]")
        if old["visibility_active"] and new["visibility_active"] != old["visibility_active"]:
            raise PropagationError(f"合并后人工 visibility 被改变: shape[{idx}]")
        if old["occluded_by_active"] and new["occluded_by_active"] != old["occluded_by_active"]:
            raise PropagationError(f"合并后人工 occluded_by 被改变: shape[{idx}]")
        if old["review_status"] is not None and new["review_status"] != old["review_status"]:
            if not (old["review_status"] == "pending"):
                raise PropagationError(f"合并后人工 review_status 被改变: shape[{idx}]")
    if before["image_active"] and after["image_active"] != before["image_active"]:
        raise PropagationError("合并后人工 Image Flags 被改变")
    for key in ("description", "version", "imagePath", "imageWidth", "imageHeight", "shape_count"):
        if before[key] != after[key]:
            raise PropagationError(f"合并后 frame 字段 {key} 被改变")
    return merged, sources


def _occluded_by_tokens_from_value(value: Any) -> list[str] | None:
    if value is None:
        return ["none"]
    if isinstance(value, str):
        if value == "unknown":
            return ["unknown"]
        if value == "other" or CAT_TOKEN_RE.fullmatch(value):
            return [value]
        return None
    if isinstance(value, list) and value:
        tokens = list(value)
        if "none" in tokens or "unknown" in tokens:
            return None
        if all(isinstance(token, str) and (token == "other" or CAT_TOKEN_RE.fullmatch(token)) for token in tokens):
            return tokens
    return None


def assess_boxes_vs_tracking(
    frame_index: int,
    boxes: Sequence[Sequence[float]],
    tracking: VideoTracking,
    *,
    width: int,
    height: int,
    min_iou: float = DEFAULT_MIN_TRACK_IOU,
) -> dict[str, Any]:
    """基于现有目标框与 ByteTrack 检测的漏检/误检/合并框风险提示。"""
    dets = tracking.frames.get(frame_index, [])
    matched_tids: dict[int, int] = {}
    matched_det_indices: set[int] = set()
    box_details: list[dict[str, Any]] = []
    for index, box in enumerate(boxes):
        best_iou = 0.0
        best_det_index: int | None = None
        best_tid: int | None = None
        for det_index, det in enumerate(dets):
            iou = _iou(box, det["bbox"])
            if iou > best_iou:
                best_iou, best_det_index, best_tid = iou, det_index, det.get("track_id")
        matched = best_iou >= min_iou and best_det_index is not None
        if matched:
            matched_det_indices.add(best_det_index)
            tid = best_tid
            if tid is not None:
                matched_tids[tid] = matched_tids.get(tid, 0) + 1
        box_details.append(
            {
                "box_index": index,
                "bbox": list(box),
                "matched_track_id": best_tid if matched else None,
                "match_iou": round(best_iou, 4),
                "matched": matched,
            }
        )
    unmatched_boxes = [item["box_index"] for item in box_details if not item["matched"]]
    duplicate_track_matches = sorted(tid for tid, count in matched_tids.items() if count > 1)
    unmatched_track_dets = [
        {"index": det_index, "track_id": det.get("track_id"), "bbox": det["bbox"]}
        for det_index, det in enumerate(dets)
        if det_index not in matched_det_indices
    ]
    merged_pairs = []
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            containment = _overlap_fraction(boxes[i], boxes[j])
            iou = _iou(boxes[i], boxes[j])
            if containment >= 0.85 or iou >= 0.60:
                merged_pairs.append({"i": i, "j": j, "containment": round(containment, 4), "iou": round(iou, 4)})
    oob_boxes = []
    for index, box in enumerate(boxes):
        if box[0] < 0 or box[1] < 0 or box[2] > width or box[3] > height:
            oob_boxes.append(
                {
                    "box_index": index,
                    "bbox": list(box),
                    "excess_right": round(max(0.0, box[2] - width), 6),
                    "excess_bottom": round(max(0.0, box[3] - height), 6),
                }
            )
    risk_score = (
        2 * len(unmatched_track_dets)
        + 2 * len(merged_pairs)
        + len(unmatched_boxes)
        + len(duplicate_track_matches)
        + 3 * len(oob_boxes)
    )
    return {
        "frame_index": frame_index,
        "source_box_count": len(boxes),
        "tracking_detection_count": len(dets),
        "matched_box_count": len(boxes) - len(unmatched_boxes),
        "unmatched_source_boxes": unmatched_boxes,
        "unmatched_tracking_detections": unmatched_track_dets,
        "duplicate_track_matches": duplicate_track_matches,
        "merged_or_duplicate_box_pairs": merged_pairs,
        "bbox_oob_boxes": oob_boxes,
        "risk_score": risk_score,
        "requires_bbox_review": bool(
            unmatched_track_dets or merged_pairs or unmatched_boxes or duplicate_track_matches or oob_boxes
        ),
        "box_details": box_details,
    }


def _gold_eval_for_prediction(
    pred: dict[str, Any],
    gold: dict[str, Any],
    *,
    method: str,
) -> dict[str, Any]:
    """对比单帧预测与人工 gold（仅统计 gold 有效已填字段；缺失/非法 gold 单独记录）。"""
    metrics = {
        field: {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0}
        for field in ("group_id", "visibility", "occluded_by", "image_flag")
    }
    errors: list[dict[str, Any]] = []
    gold_missing: list[dict[str, Any]] = []
    gold_invalid: list[dict[str, Any]] = []
    frames_count = len(gold["shapes"])
    if method == "b16":
        pred_boxes = pred["boxes"]
        img_known = bool(pred.get("image_flag_propagated") and pred.get("image_flag_candidate") in OCCLUSION_VALUES)
        img_value = pred.get("image_flag_candidate") if img_known else None
    else:
        pred_boxes = pred["boxes"]
        img_known = pred.get("image_occlusion_level") not in (None, "unknown")
        img_value = pred.get("image_occlusion_level") if img_known else None
    for idx in range(frames_count):
        gold_shape = gold["shapes"][idx]
        pb = pred_boxes[idx]
        # group id
        if gold_shape["group_id_filled"]:
            metrics["group_id"]["total"] += 1
            if method == "b16":
                p_known = pb.get("group_id") is not None
                p_value = pb.get("group_id")
            else:
                p_known = pb.get("group_id_candidate") is not None
                p_value = pb.get("group_id_candidate")
            if not p_known:
                metrics["group_id"]["unknown"] += 1
            elif p_value == gold_shape["group_id"]:
                metrics["group_id"]["known"] += 1
                metrics["group_id"]["correct"] += 1
            else:
                metrics["group_id"]["known"] += 1
                metrics["group_id"]["wrong"] += 1
                errors.append(
                    {
                        "frame_index": gold["frame_index"],
                        "shape_index": idx,
                        "field": "group_id",
                        "pred": p_value,
                        "gold": gold_shape["group_id"],
                    }
                )
        else:
            gold_missing.append({"frame_index": gold["frame_index"], "shape_index": idx, "field": "group_id"})
        # visibility
        if gold_shape["visibility_valid"] and gold_shape["visibility_filled"]:
            metrics["visibility"]["total"] += 1
            if method == "b16":
                p_known = bool(
                    pb.get("visibility_propagated")
                    and pb.get("visibility_candidate") in ("visible", "partial", "heavy")
                )
                p_value = pb.get("visibility_candidate") if p_known else None
            else:
                p_known = pb.get("visibility") != "unknown" and pb.get("visibility") is not None
                p_value = pb.get("visibility") if p_known else None
            if not p_known:
                metrics["visibility"]["unknown"] += 1
            elif p_value == gold_shape["visibility"]:
                metrics["visibility"]["known"] += 1
                metrics["visibility"]["correct"] += 1
            else:
                metrics["visibility"]["known"] += 1
                metrics["visibility"]["wrong"] += 1
                errors.append(
                    {
                        "frame_index": gold["frame_index"],
                        "shape_index": idx,
                        "field": "visibility",
                        "pred": p_value,
                        "gold": gold_shape["visibility"],
                    }
                )
        else:
            gold_invalid.append(
                {
                    "frame_index": gold["frame_index"],
                    "shape_index": idx,
                    "field": "visibility",
                    "active": gold_shape["visibility_active"],
                }
            )
        # occluded_by
        if gold_shape["occluded_by_valid"] and gold_shape["occluded_by_filled"]:
            metrics["occluded_by"]["total"] += 1
            if method == "b16":
                p_known = bool(pb.get("occluded_by_propagated")) and pb.get("occluded_by_candidate") != "unknown"
                p_value = pb.get("occluded_by_candidate") if p_known else None
            else:
                p_known = pb.get("occluded_by") != "unknown"
                p_value = pb.get("occluded_by") if p_known else None
            if not p_known:
                metrics["occluded_by"]["unknown"] += 1
            elif _norm_occ(p_value) == _norm_occ(gold_shape["occluded_by"]):
                metrics["occluded_by"]["known"] += 1
                metrics["occluded_by"]["correct"] += 1
            else:
                metrics["occluded_by"]["known"] += 1
                metrics["occluded_by"]["wrong"] += 1
                errors.append(
                    {
                        "frame_index": gold["frame_index"],
                        "shape_index": idx,
                        "field": "occluded_by",
                        "pred": p_value,
                        "gold": gold_shape["occluded_by"],
                    }
                )
        else:
            gold_invalid.append(
                {
                    "frame_index": gold["frame_index"],
                    "shape_index": idx,
                    "field": "occluded_by",
                    "tokens": gold_shape["occluded_by_tokens"],
                }
            )
    if gold["image_flag_valid"] and gold["image_flag_filled"]:
        metrics["image_flag"]["total"] += 1
        if not img_known:
            metrics["image_flag"]["unknown"] += 1
        elif img_value == gold["image_flag"]:
            metrics["image_flag"]["known"] += 1
            metrics["image_flag"]["correct"] += 1
        else:
            metrics["image_flag"]["known"] += 1
            metrics["image_flag"]["wrong"] += 1
            errors.append(
                {
                    "frame_index": gold["frame_index"],
                    "shape_index": None,
                    "field": "image_flag",
                    "pred": img_value,
                    "gold": gold["image_flag"],
                }
            )
    else:
        gold_invalid.append(
            {
                "frame_index": gold["frame_index"],
                "shape_index": None,
                "field": "image_flag",
                "active": gold["image_flag_active"],
            }
        )
    return {"metrics": metrics, "errors": errors, "gold_missing": gold_missing, "gold_invalid": gold_invalid}


def _norm_occ(value: Any) -> Any:
    if isinstance(value, list):
        return sorted(value)
    return value


def _aggregate_field_metrics(per_frame: Sequence[dict[str, Any]]) -> dict[str, Any]:
    totals = {
        field: {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0}
        for field in ("group_id", "visibility", "occluded_by", "image_flag")
    }
    errors: list[dict[str, Any]] = []
    for item in per_frame:
        frame_metrics = item["metrics"]
        for field in totals:
            for key in totals[field]:
                totals[field][key] += frame_metrics[field][key]
        errors.extend(item["errors"])
    for field, counts in totals.items():
        counts["coverage"] = round(counts["known"] / counts["total"], 4) if counts["total"] else None
        counts["accuracy_known"] = round(counts["correct"] / counts["known"], 4) if counts["known"] else None
        counts["accuracy_all"] = round(counts["correct"] / counts["total"], 4) if counts["total"] else None
    total_fields = sum(counts["total"] for counts in totals.values())
    correct_fields = sum(counts["correct"] for counts in totals.values())
    wrong_fields = sum(counts["wrong"] for counts in totals.values())
    unknown_fields = sum(counts["unknown"] for counts in totals.values())
    return {
        "fields": totals,
        "total_fields": total_fields,
        "correct_fields": correct_fields,
        "wrong_fields": wrong_fields,
        "unknown_fields": unknown_fields,
        "needs_manual_fields": total_fields - correct_fields,
        "errors": errors,
    }


def run_leave_one_keyframe_out_validation(
    spec: VideoSpec,
    metadata: dict[str, Any],
    records: dict[int, dict[str, Any]],
    tracking: VideoTracking,
    *,
    max_gap: int = DEFAULT_MAX_GAP_FRAMES,
    min_box_iou: float = DEFAULT_MIN_BOX_IOU,
    max_pair_diff: float = DEFAULT_MAX_PAIR_OVERLAP_DIFF,
) -> dict[str, Any]:
    """逐个人工关键帧留出验证（B1.6 泛化保守规则 vs B1.5 规则同条件重算）。"""
    width, height = int(metadata["width"]), int(metadata["height"])
    expected = sorted(int(fi) for fi in spec.expected_keyframes)
    present = [fi for fi in expected if fi in records]
    attr_records = {fi: frame_attr_record(records[fi]["data"]) for fi in present}
    usable_shape_anchors = [fi for fi in present if frame_shape_attrs_complete(attr_records[fi])]
    # 每个关键帧的 gold 填充状态
    per_frame_b16: list[dict[str, Any]] = []
    per_frame_b15: list[dict[str, Any]] = []
    folds: list[dict[str, Any]] = []
    for holdout in present:
        anchors = [fi for fi in usable_shape_anchors if fi != holdout]
        anchor_records = {fi: attr_records[fi] for fi in anchors}
        anchor_map = build_anchor_track_map(anchor_records, anchors, tracking)
        target_data = records[holdout]["data"]
        boxes = [
            {"bbox": bbox_of_shape(shape), "score": shape.get("score")} for shape in (target_data.get("shapes") or [])
        ]
        gold = attr_records[holdout]
        gold["frame_index"] = holdout
        pred16 = propagate_frame_attributes(
            holdout,
            boxes,
            tracking,
            anchor_map["track_to_group_id"],
            anchor_records,
            prefilled_gids=None,
            max_gap=max_gap,
            min_box_iou=min_box_iou,
            max_pair_diff=max_pair_diff,
        )
        pred15 = predict_frame_attributes(
            holdout,
            width,
            height,
            boxes,
            tracking,
            anchor_map["track_to_group_id"],
            image_bgr=None,
        )
        eval16 = _gold_eval_for_prediction(pred16, gold, method="b16")
        eval15 = _gold_eval_for_prediction(pred15, gold, method="b15")
        per_frame_b16.append(
            {
                **eval16,
                "frame_index": holdout,
                "anchor_frame": pred16["anchor_frame"],
                "anchor_evidence": pred16["anchor_evidence"],
            }
        )
        per_frame_b15.append({**eval15, "frame_index": holdout})
        folds.append(
            {
                "holdout_frame": holdout,
                "heldout_excluded_from_anchors": holdout not in anchors,
                "validation_labels_read_after_prediction": True,
                "usable_shape_anchor_frames": anchors,
                "usable_shape_anchor_count": len(anchors),
                "anchor_track_to_group_id": {str(k): v for k, v in anchor_map["track_to_group_id"].items()},
                "anchor_conflicts": anchor_map["conflicting_track_votes"],
                "target_box_count": len(boxes),
                "b16_anchor_frame": pred16["anchor_frame"],
                "b16_anchor_reason": pred16["anchor_evidence"]["reason"],
                "b16_anchor_gap": pred16["anchor_evidence"].get("gap_frames"),
                "b16_metrics": eval16["metrics"],
                "b15_metrics": eval15["metrics"],
                "gold_missing": eval16["gold_missing"],
                "gold_invalid": eval16["gold_invalid"],
            }
        )
    agg16 = _aggregate_field_metrics(per_frame_b16)
    agg15 = _aggregate_field_metrics(per_frame_b15)
    comparison = {
        "correct_fields_b16": agg16["correct_fields"],
        "correct_fields_b15": agg15["correct_fields"],
        "correct_fields_gain": agg16["correct_fields"] - agg15["correct_fields"],
        "wrong_fields_b16": agg16["wrong_fields"],
        "wrong_fields_b15": agg15["wrong_fields"],
        "wrong_fields_reduction": agg15["wrong_fields"] - agg16["wrong_fields"],
        "unknown_fields_b16": agg16["unknown_fields"],
        "unknown_fields_b15": agg15["unknown_fields"],
        "manual_fields_b16": agg16["needs_manual_fields"],
        "manual_fields_b15": agg15["needs_manual_fields"],
        "manual_fields_reduction": agg15["needs_manual_fields"] - agg16["needs_manual_fields"],
    }
    return {
        "video_key": spec.key,
        "method": {
            "fold_type": "leave-one-keyframe-out（关键帧稀疏，未做连续时间段留出；每折排除留出帧，留出帧只读 bbox 用于预测、标签在预测后评估）",
            "keyframes": expected,
            "present_keyframes": present,
            "usable_shape_complete_anchors": usable_shape_anchors,
            "thresholds": {
                "max_gap_frames": max_gap,
                "min_box_iou": min_box_iou,
                "max_pair_overlap_diff": max_pair_diff,
                "min_anchor_iou": DEFAULT_MIN_ANCHOR_IOU,
                "min_track_iou": DEFAULT_MIN_TRACK_IOU,
            },
            "b16_generalization": "沿用 B1.6 时间距离/IoU/成对重叠门槛，并新增：目标全部 shape 需有已知身份、锚点与目标 Group ID 集合必须一致（不固定猫数但数量/身份集合须匹配）、遮挡引用必须存在于目标帧；不满足则属性/Image Flag 不传播。",
            "b15_baseline": "同一留出帧、同一人工 bbox 输入（含 score）、同一锚点 track→group_id 映射下重算现有 predict_frame_attributes；不是 B1.5 原始 5 张试标的数字。",
            "limitation": "关键帧数量少且时间跨度大（>>>35 帧），逐关键帧留出时可用锚点进一步减少，覆盖率和统计置信度有限；留出帧的缺失/非法字段不作为 gold 计入评估。",
        },
        "folds": folds,
        "b16_generalized": agg16,
        "b15_same_conditions": agg15,
        "comparison": comparison,
    }


def raw_ai_box_diff(
    spec: VideoSpec,
    metadata: dict[str, Any],
    records: dict[int, dict[str, Any]],
    tracking: VideoTracking,
    raw_ai_boxes: dict[int, list[dict[str, Any]]],
    *,
    max_gap: int = DEFAULT_MAX_GAP_FRAMES,
) -> dict[str, Any]:
    """比较人工关键帧 bbox 与原始 AI bbox，并评估 AI bbox 上属性传播影响。"""
    expected = sorted(int(fi) for fi in spec.expected_keyframes)
    del metadata
    present = [fi for fi in expected if fi in records]
    attr_records = {fi: frame_attr_record(records[fi]["data"]) for fi in present}
    usable_shape_anchors = [fi for fi in present if frame_shape_attrs_complete(attr_records[fi])]
    per_frame: list[dict[str, Any]] = []
    per_frame_pred_eval: list[dict[str, Any]] = []
    totals = {
        "human_boxes": 0,
        "raw_ai_boxes": 0,
        "matched_boxes": 0,
        "human_unmatched_missed_or_added": 0,
        "ai_unmatched_false_or_extra": 0,
        "adjusted_matched_boxes": 0,
        "unchanged_matched_boxes": 0,
        "merged_ai_boxes": 0,
        "frames_with_ai_merged_box": [],
        "frames_with_missed_human_box": [],
        "frames_with_extra_ai_box": [],
    }
    for fi in present:
        human = attr_records[fi]
        human_boxes = [shape["bbox"] for shape in human["shapes"]]
        totals["human_boxes"] += len(human_boxes)
        if fi not in raw_ai_boxes:
            per_frame.append(
                {
                    "frame_index": fi,
                    "raw_ai_available": False,
                    "reason": "raw_ai_boxes_not_available_in_backups_or_trial_manifest",
                    "human_box_count": len(human_boxes),
                }
            )
            continue
        ai_boxes = [item["bbox"] for item in raw_ai_boxes[fi]]
        totals["raw_ai_boxes"] += len(ai_boxes)
        # 贪心一对一匹配（IoU>=0.5）
        matched_human: set[int] = set()
        matched_ai: set[int] = set()
        pair_rows: list[dict[str, Any]] = []
        for ai_index, ai_box in enumerate(ai_boxes):
            best = max(
                (
                    (_iou(ai_box, human_box), human_index)
                    for human_index, human_box in enumerate(human_boxes)
                    if human_index not in matched_human
                ),
                default=(0.0, None),
            )
            best_iou, human_index = best
            if human_index is not None and best_iou >= 0.5:
                matched_human.add(human_index)
                matched_ai.add(ai_index)
                same = all(abs(a - b) < 1e-6 for a, b in zip(ai_box, human_boxes[human_index]))
                if same:
                    totals["unchanged_matched_boxes"] += 1
                else:
                    totals["adjusted_matched_boxes"] += 1
                pair_rows.append(
                    {
                        "ai_index": ai_index,
                        "human_index": human_index,
                        "iou": round(best_iou, 4),
                        "unchanged": same,
                        "max_delta": round(max(abs(a - b) for a, b in zip(ai_box, human_boxes[human_index])), 4),
                    }
                )
        unmatched_human = [index for index in range(len(human_boxes)) if index not in matched_human]
        unmatched_ai = [index for index in range(len(ai_boxes)) if index not in matched_ai]
        # 合并框：一个 AI 框覆盖多个 human 框（包含度>=0.5）
        merged_ai = []
        for ai_index, ai_box in enumerate(ai_boxes):
            covered = [h_index for h_index, h_box in enumerate(human_boxes) if _overlap_fraction(ai_box, h_box) >= 0.5]
            if len(covered) >= 2:
                merged_ai.append({"ai_index": ai_index, "covered_human_indices": covered, "bbox": ai_box})
        totals["matched_boxes"] += len(pair_rows)
        totals["human_unmatched_missed_or_added"] += len(unmatched_human)
        totals["ai_unmatched_false_or_extra"] += len(unmatched_ai)
        totals["merged_ai_boxes"] += len(merged_ai)
        if merged_ai:
            totals["frames_with_ai_merged_box"].append(fi)
        if unmatched_human:
            totals["frames_with_missed_human_box"].append(fi)
        if unmatched_ai:
            totals["frames_with_extra_ai_box"].append(fi)
        per_frame.append(
            {
                "frame_index": fi,
                "raw_ai_available": True,
                "human_box_count": len(human_boxes),
                "raw_ai_box_count": len(ai_boxes),
                "pairs": pair_rows,
                "human_unmatched_indices": unmatched_human,
                "ai_unmatched_indices": unmatched_ai,
                "merged_ai_boxes": merged_ai,
            }
        )
        # 在原始 AI bbox 上做留出预测（同一锚点：排除留出帧的完整 shape 锚点）
        anchors = [anchor for anchor in usable_shape_anchors if anchor != fi]
        anchor_records = {anchor: attr_records[anchor] for anchor in anchors}
        anchor_map = build_anchor_track_map(anchor_records, anchors, tracking)
        boxes_ai = [{"bbox": item["bbox"], "score": item.get("score")} for item in raw_ai_boxes[fi]]
        pred_ai = propagate_frame_attributes(
            fi,
            boxes_ai,
            tracking,
            anchor_map["track_to_group_id"],
            anchor_records,
            prefilled_gids=None,
            max_gap=max_gap,
        )
        # 以匹配的人工框为 gold，仅评估被 AI 框覆盖的匹配框；未匹配 human 框计为未覆盖
        metrics = {
            field: {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0}
            for field in ("group_id", "visibility", "occluded_by")
        }
        for pair in pair_rows:
            ai_index = pair["ai_index"]
            human_index = pair["human_index"]
            gold_shape = human["shapes"][human_index]
            pb = pred_ai["boxes"][ai_index]
            if gold_shape["group_id_filled"]:
                metrics["group_id"]["total"] += 1
                p_known = pb.get("group_id") is not None
                if not p_known:
                    metrics["group_id"]["unknown"] += 1
                elif pb.get("group_id") == gold_shape["group_id"]:
                    metrics["group_id"]["known"] += 1
                    metrics["group_id"]["correct"] += 1
                else:
                    metrics["group_id"]["known"] += 1
                    metrics["group_id"]["wrong"] += 1
            if gold_shape["visibility_valid"] and gold_shape["visibility_filled"]:
                metrics["visibility"]["total"] += 1
                p_known = bool(
                    pb.get("visibility_propagated")
                    and pb.get("visibility_candidate") in ("visible", "partial", "heavy")
                )
                if not p_known:
                    metrics["visibility"]["unknown"] += 1
                elif pb.get("visibility_candidate") == gold_shape["visibility"]:
                    metrics["visibility"]["known"] += 1
                    metrics["visibility"]["correct"] += 1
                else:
                    metrics["visibility"]["known"] += 1
                    metrics["visibility"]["wrong"] += 1
            if gold_shape["occluded_by_valid"] and gold_shape["occluded_by_filled"]:
                metrics["occluded_by"]["total"] += 1
                p_known = bool(pb.get("occluded_by_propagated")) and pb.get("occluded_by_candidate") != "unknown"
                if not p_known:
                    metrics["occluded_by"]["unknown"] += 1
                elif _norm_occ(pb.get("occluded_by_candidate")) == _norm_occ(gold_shape["occluded_by"]):
                    metrics["occluded_by"]["known"] += 1
                    metrics["occluded_by"]["correct"] += 1
                else:
                    metrics["occluded_by"]["known"] += 1
                    metrics["occluded_by"]["wrong"] += 1
        per_frame_pred_eval.append(
            {
                "frame_index": fi,
                "anchor_frame": pred_ai["anchor_frame"],
                "anchor_reason": pred_ai["anchor_evidence"]["reason"],
                "matched_box_count": len(pair_rows),
                "unmatched_human_box_count": len(unmatched_human),
                "unmatched_ai_box_count": len(unmatched_ai),
                "image_flag_propagated": pred_ai.get("image_flag_propagated"),
                "image_flag_candidate": pred_ai.get("image_flag_candidate"),
                "metrics": metrics,
            }
        )
    # 汇总 AI 框属性评估（仅匹配框）
    pred_totals = {
        field: {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0}
        for field in ("group_id", "visibility", "occluded_by")
    }
    for item in per_frame_pred_eval:
        for field in pred_totals:
            for key in pred_totals[field]:
                pred_totals[field][key] += item["metrics"][field][key]
    for field, counts in pred_totals.items():
        counts["coverage"] = round(counts["known"] / counts["total"], 4) if counts["total"] else None
        counts["accuracy_known"] = round(counts["correct"] / counts["known"], 4) if counts["known"] else None
    return {
        "video_key": spec.key,
        "raw_ai_available_frames": sorted(fi for fi in present if fi in raw_ai_boxes),
        "raw_ai_unavailable_frames": sorted(fi for fi in present if fi not in raw_ai_boxes),
        "totals": totals,
        "per_frame": per_frame,
        "ai_box_prediction_eval": {
            "note": "在原始 AI bbox 上使用相同锚点与 B1.6 泛化规则预测，仅对能匹配到人工框（IoU>=0.5）的 AI 框对比人工标签；未匹配 human 框代表 AI 漏检/合并/需人工补框，不计入已覆盖精度；不得将此与人工修正框上的准确率混同。",
            "fields": pred_totals,
            "per_frame": per_frame_pred_eval,
        },
    }


def assess_pending_frames(
    spec: VideoSpec,
    metadata: dict[str, Any],
    records: dict[int, dict[str, Any]],
    tracking: VideoTracking,
    *,
    keyframe_indices: Sequence[int],
    max_gap: int = DEFAULT_MAX_GAP_FRAMES,
) -> dict[str, Any]:
    """对待复核帧输出风险排序与工作量统计（不生成候选 JSON）。"""
    width, height = int(metadata["width"]), int(metadata["height"])
    keyframes = sorted(int(fi) for fi in keyframe_indices)
    pending = [fi for fi in sorted(records) if fi not in set(keyframes)]
    risk_frames: list[dict[str, Any]] = []
    total_shapes = 0
    total_fields = 0
    human_filled = 0
    missing_fields = 0
    missing_image_flags = 0
    for fi in pending:
        data = records[fi]["data"]
        attr = frame_attr_record(data)
        shapes = data.get("shapes") or []
        boxes = [bbox_of_shape(shape) for shape in shapes]
        total_shapes += len(shapes)
        for shape_info in attr["shapes"]:
            for field in ("group_id", "visibility", "occluded_by"):
                total_fields += 1
                filled = shape_info[f"{field}_filled"] if field != "group_id" else shape_info["group_id_filled"]
                if field == "visibility" and shape_info["visibility_filled"] and shape_info["visibility_valid"]:
                    filled = True
                elif field == "occluded_by" and shape_info["occluded_by_filled"] and shape_info["occluded_by_valid"]:
                    filled = True
                if filled:
                    human_filled += 1
                else:
                    missing_fields += 1
        total_fields += 1
        if attr["image_flag_valid"] and attr["image_flag_filled"]:
            human_filled += 1
        else:
            missing_image_flags += 1
            missing_fields += 1
        box_assessment = assess_boxes_vs_tracking(fi, boxes, tracking, width=width, height=height)
        nearest_keyframe = min(keyframes, key=lambda k: abs(k - fi)) if keyframes else None
        nearest_gap = None if nearest_keyframe is None else abs(nearest_keyframe - fi)
        risk_frames.append(
            {
                "frame_index": fi,
                "shape_count": len(shapes),
                "nearest_keyframe": nearest_keyframe,
                "nearest_keyframe_gap_frames": nearest_gap,
                "within_max_gap": nearest_gap is not None and nearest_gap <= max_gap,
                **box_assessment,
            }
        )
    risk_frames.sort(key=lambda item: (-item["risk_score"], item["frame_index"]))
    suspected_bbox_frames = [item["frame_index"] for item in risk_frames if item["requires_bbox_review"]]
    return {
        "video_key": spec.key,
        "pending_frames_count": len(pending),
        "pending_frames": pending,
        "total_shapes": total_shapes,
        "total_fields": total_fields,
        "human_filled_fields": human_filled,
        "missing_fields": missing_fields,
        "missing_image_flags": missing_image_flags,
        "auto_filled_fields": 0,
        "suspected_bbox_review_frames_count": len(suspected_bbox_frames),
        "suspected_bbox_review_frames": suspected_bbox_frames,
        "risk_frames": risk_frames,
        "note": "风险清单来自源 bbox 与 ByteTrack 检测匹配/重叠/越界启发式，仅提示人工优先检查；不自动增删改框。",
    }


def evaluate_candidate_gate(
    keyframe_acceptance: dict[str, Any],
    validation: dict[str, Any],
) -> dict[str, Any]:
    """候选生成门槛：严格关键帧验收必须通过 + 验证显示实际辅助价值且错误风险可接受。"""
    reasons: list[str] = []
    if not keyframe_acceptance.get("accepted"):
        reasons.append(f"关键帧严格验收未通过: {keyframe_acceptance.get('blocking_reasons')}")
    comparison = validation.get("comparison", {})
    correct_b16 = int(comparison.get("correct_fields_b16", 0))
    correct_b15 = int(comparison.get("correct_fields_b15", 0))
    manual_b16 = int(comparison.get("manual_fields_b16", 0))
    manual_b15 = int(comparison.get("manual_fields_b15", 0))
    wrong_b16 = int(comparison.get("wrong_fields_b16", 0))
    wrong_b15 = int(comparison.get("wrong_fields_b15", 0))
    if not (correct_b16 > correct_b15):
        reasons.append("B1.6 泛化规则正确字段数未超过 B1.5 同条件基线")
    if not (manual_b16 < manual_b15 and manual_b16 <= manual_b15 * 0.8):
        reasons.append("B1.6 泛化规则仍需人工处理字段未达到比 B1.5 减少至少 20% 的门槛")
    if not (wrong_b16 <= max(0, wrong_b15) * 0.25):
        reasons.append("B1.6 泛化规则错误传播字段超过 B1.5 基线的 25% 或存在不可接受错误风险")
    return {
        "passed": not reasons,
        "reasons": reasons,
        "criteria": "关键帧严格验收通过 + correct_fields_b16 > b15 + manual_fields_b16 < b15 且 <=80% b15 + wrong_fields_b16 <=25% b15",
        "comparison": comparison,
    }


def copy_backup_native_json(source_batch_dir: Path, backup_dir: Path, *, expected_total: int = 143) -> dict[str, Any]:
    """备份当前 preannotation_batch 全部原生 JSON（如 143 份）并记录 SHA256。"""
    if backup_dir.exists():
        raise PropagationError(f"备份目录已存在，拒绝覆盖: {backup_dir}")
    files = sorted(source_batch_dir.glob("*/images/*.json"))
    if len(files) != expected_total:
        raise PropagationError(f"源原生 JSON 数量 {len(files)} != 预期 {expected_total}")
    backup_dir.mkdir(parents=True, exist_ok=False)
    entries = []
    for src in files:
        rel = src.relative_to(source_batch_dir)
        video_key = rel.parts[0]
        dst = backup_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        src_sha = sha256_file(src)
        if dst.read_bytes() != src.read_bytes():
            raise PropagationError(f"备份后字节不一致: {src}")
        data = read_json(src)
        entries.append(
            {
                "video_key": video_key,
                "frame_index": int(src.stem.rsplit("_", 1)[1]),
                "source_path": str(src),
                "relative_path": str(rel).replace("\\", "/"),
                "backup_path": str(dst),
                "sha256": src_sha,
                "bytes": src.stat().st_size,
                "verified_identical": True,
                "native_state": classify_frame_state(data)["state"],
                "checked": data.get("checked"),
            }
        )
    by_video: dict[str, int] = Counter(entry["video_key"] for entry in entries)
    manifest = {
        "schema_version": "1.0",
        "stage": "B1.9",
        "created_at_utc": utc_now(),
        "tool": "scripts/multi_video_attribute_propagation.py",
        "purpose": "备份 preannotation_batch 全部最新原生 JSON 并记录 SHA256（B1.9 阶段开始前）",
        "source_batch_dir": str(source_batch_dir),
        "counts": {"total": len(entries), "by_video": dict(by_video)},
        "entries": entries,
    }
    write_json_exclusive(backup_dir / "backup_manifest.json", manifest)
    manifest["manifest_sha256"] = sha256_file(backup_dir / "backup_manifest.json")
    return manifest
