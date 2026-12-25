"""Stage B1.6：Eating 视频人工关键帧属性传播（独立留出验证 + 受保护候选补全）。

定位：减少人工重复填写，不追求全自动遮挡识别；仅复用现有 YOLO26n/ByteTrack/OpenCV/原生 JSON。

核心约束：
- 仅处理 Eating 视频；26 张完整人工标注作为关键帧（人工修正 bbox + Group ID + Visibility +
  Occluded by + Image Flags 均来自人工）。
- 独立留出验证：按连续时间段划分的 7 个 block 逐一留出；留出帧不参与该 fold 的 track→gid
  锚点投票，也不读取其人工属性作为预测依据（预测阶段只读取 bbox 坐标；评估阶段才读取人工答案）。
- 传播条件（不无条件复制远距离关键帧）：
    1) 目标帧所有识别框通过 ByteTrack 检测框匹配 + 非验证锚点 track→group_id 投票得到身份；
       同帧重复身份冲突全部降级为 unknown；
    2) 最近同帧布局匹配的关键帧距离 <= MAX_GAP_FRAMES (=35 帧 ≈1.17 s @29.97fps)；
    3) 目标帧与关键帧同 gid 的框 IoU >= 0.50，且全部已识别 gid 对的相对重叠比例差 <= 0.35；
    4) 遮挡来源引用的猫身份必须在目标帧最终身份集合中（防自指/悬空）；否则不传播该字段。
- 不满足条件 -> 该属性不填（unfilled）/unknown，不猜测。
- `--mode validate`：在独立目录输出 7 个连续时间 fold 的验证记录与指标，不修改任何标注。
- `--mode complete`：仅在验证效果满足条件时使用；对 Eating 22 张部分人工标注帧在独立目录生成
  候选补全结果：严格保留全部人工字段/bbox/显式 unknown，只补缺失字段，有 AI 新增属性则
  checked=false；记录 human/ai_candidate/unfilled 来源与传播依据；不修改 preannotation_batch 与
  B1.5 输出目录。
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
import sys
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from app.tracking_main import DEFAULT_CONFIG_PATH, load_tracking_config  # noqa: E402
from scripts.preannotate_occlusion_frames import (  # noqa: E402
    IMAGE_FLAG_KEYS,
    LABEL_FLAG_KEYS,
    OCCLUSION_STUDY_DIR,
    verify_official_model,
)
from scripts.smart_attribute_preannotate import (  # noqa: E402
    BATCH_DIR,
    OCCLUDED_BY_FLAG_KEYS,
    VISIBILITY_FLAG_KEYS,
    VideoTracking,
    _human_snapshot,
    _iou,
    _match_box_to_track,
    _shape_flag_state,
    bbox_of_shape,
    classify_frame_state,
    occluded_by_flags_from_value,
    track_full_video,
)

BACKUP_B16_DIR = AI_SERVICE_ROOT / "outputs" / "preannotation_batch_backup_b16"
EATING_KEY = "eating"
NATIVE_VERSION = "4.3.5"
HOLDOUT_BLOCKS: list[tuple[str, list[int]]] = [
    ("B1_f1", [1]),
    ("B2_f36_39", [36, 37, 38, 39]),
    ("B3_f66_73", [66, 67, 68, 73]),
    ("B4_f129_133", [129, 130, 131, 132, 133]),
    ("B5_f145_150", [145, 146, 147, 148, 149, 150]),
    ("B6_f160_164", [160, 161, 162, 163, 164]),
    ("B7_f249", [249]),
]
MAX_GAP_FRAMES = 35
MIN_BOX_IOU = 0.50
MAX_PAIR_OVERLAP_DIFF = 0.35
MIN_ANCHOR_IOU = 0.45


class PropagationError(ValueError):
    """输入/保护/输出条件不满足。"""


@dataclass(frozen=True)
class EatingFrameRecord:
    frame_index: int
    filename: str
    path: Path
    data: dict[str, Any]
    state: str


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_json_exclusive(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _ensure_new_dir(path: Path) -> None:
    if path.exists():
        raise PropagationError(f"输出目录已存在，拒绝覆盖: {path}")
    resolved = path.resolve()
    for forbidden in [
        OCCLUSION_STUDY_DIR.resolve(),
        BATCH_DIR.resolve(),
        (AI_SERVICE_ROOT / "outputs" / "smart_preannotation_batch").resolve(),
        (AI_SERVICE_ROOT / "outputs" / "smart_preannotation_trial").resolve(),
    ]:
        if resolved == forbidden or forbidden in resolved.parents:
            raise PropagationError(f"输出目录不能指向受保护目录: {path}")


def _overlap_fraction(a: Sequence[float], b: Sequence[float]) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    iw, ih = max(0.0, x2 - x1), max(0.0, y2 - y1)
    if iw <= 0 or ih <= 0:
        return 0.0
    inter = iw * ih
    amin = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return inter / amin if amin > 0 else 0.0


def extract_occluded_by_value(flags: dict[str, Any] | None) -> str | list[str] | None:
    flags = flags or {}
    active = sorted(k.replace("occluded_by_", "") for k in OCCLUDED_BY_FLAG_KEYS if flags.get(k) is True)
    if active == ["none"]:
        return None
    if not active:
        return "unknown"
    if len(active) == 1:
        return active[0]
    return active


def extract_visibility_value(flags: dict[str, Any] | None) -> str | None:
    flags = flags or {}
    active = [k.replace("visibility_", "") for k in VISIBILITY_FLAG_KEYS if flags.get(k) is True]
    return active[0] if len(active) == 1 else None


def extract_image_flag_value(flags: dict[str, Any] | None) -> str | None:
    flags = flags or {}
    active = [k.replace("occlusion_", "") for k in IMAGE_FLAG_KEYS if flags.get(k) is True]
    return active[0] if len(active) == 1 else None


def frame_attr_record(data: dict[str, Any]) -> dict[str, Any]:
    shapes = []
    for shape in data.get("shapes", []):
        shapes.append(
            {
                "bbox": bbox_of_shape(shape),
                "group_id": shape.get("group_id"),
                "visibility": extract_visibility_value(shape.get("flags")),
                "occluded_by": extract_occluded_by_value(shape.get("flags")),
            }
        )
    return {
        "shapes": shapes,
        "image_flag": extract_image_flag_value(data.get("flags")),
    }


def read_boxes_only(path: Path) -> list[dict[str, Any]]:
    """只读取目标帧 bbox/score（预测阶段不读取目标帧人工属性/身份）。"""
    data = json.loads(path.read_text(encoding="utf-8"))
    return [{"bbox": bbox_of_shape(shape), "score": shape.get("score")} for shape in data.get("shapes", [])]


def build_anchor_track_map(
    frames: dict[int, dict[str, Any]],
    anchor_frame_indices: Sequence[int],
    tracking: VideoTracking,
    *,
    min_iou: float = MIN_ANCHOR_IOU,
) -> dict[str, Any]:
    """由指定关键帧（不含验证帧）的 bbox/group_id 匹配跟踪框并投票 track→group_id。"""
    votes: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    records: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []
    anchor_frames_used: set[int] = set()
    for fi in sorted(anchor_frame_indices):
        rec = frame_attr_record(frames[fi])
        dets = tracking.frames.get(fi, [])
        for si, sh in enumerate(rec["shapes"]):
            gid = sh["group_id"]
            if not isinstance(gid, int) or isinstance(gid, bool):
                unmatched.append(
                    {"frame_index": fi, "shape_index": si, "group_id": None, "reason": "anchor_missing_group_id"}
                )
                continue
            tid, overlap = _match_box_to_track(sh["bbox"], dets, min_iou=min_iou)
            if tid is None:
                unmatched.append(
                    {
                        "frame_index": fi,
                        "shape_index": si,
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
                    "shape_index": si,
                    "group_id": int(gid),
                    "track_id": int(tid),
                    "iou": round(float(overlap or 0.0), 4),
                }
            )
    track_to_gid: dict[int, int] = {}
    ambiguous: dict[int, dict[int, int]] = {}
    for tid, gvotes in votes.items():
        items = sorted(gvotes.items(), key=lambda kv: (-kv[1], kv[0]))
        if len(items) == 1 or items[0][1] > items[1][1]:
            track_to_gid[int(tid)] = int(items[0][0])
        else:
            ambiguous[int(tid)] = {int(g): int(c) for g, c in gvotes.items()}
    return {
        "track_to_group_id": track_to_gid,
        "ambiguous_tracks": {str(k): {str(g): c for g, c in v.items()} for k, v in ambiguous.items()},
        "votes": {str(tid): {str(g): c for g, c in gvotes.items()} for tid, gvotes in votes.items()},
        "anchor_records": records,
        "anchor_frames_used": sorted(anchor_frames_used),
        "unmatched_anchor_shapes": unmatched,
    }


def predict_target_identities(
    frame_index: int,
    boxes: Sequence[dict[str, Any]],
    tracking: VideoTracking,
    track_to_gid: dict[int, int],
    *,
    prefilled_gids: Sequence[int | None] | None = None,
) -> list[dict[str, Any]]:
    """对目标框预测身份；保留 prefilled 人工身份；同帧重复冲突清除为 None（unknown）。"""
    dets = tracking.frames.get(frame_index, [])
    results: list[dict[str, Any]] = []
    human_used: set[int] = set()
    raw_candidates: list[int | None] = []
    for i, box in enumerate(boxes):
        tid, overlap = _match_box_to_track(box["bbox"], dets, min_iou=0.45)
        gid = track_to_gid.get(int(tid)) if tid is not None else None
        prefilled = prefilled_gids[i] if prefilled_gids is not None and i < len(prefilled_gids) else None
        if isinstance(prefilled, int) and not isinstance(prefilled, bool):
            human_used.add(prefilled)
            raw_candidates.append(prefilled)
        else:
            raw_candidates.append(gid)
        results.append(
            {
                "index": i,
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
    cand_counts: dict[int, int] = defaultdict(int)
    for g in raw_candidates:
        if isinstance(g, int) and not isinstance(g, bool):
            cand_counts[g] += 1
    for i, res in enumerate(results):
        if res["prefilled_human_gid"] is not None:
            res["group_id"] = res["prefilled_human_gid"]
            res["identity_reason"] = "human_prefilled_preserved"
            continue
        g = raw_candidates[i]
        if g is None:
            res["identity_reason"] = "no_anchor_track_match"
        elif cand_counts.get(g, 0) > 1 or g in human_used:
            res["identity_collision"] = True
            res["identity_reason"] = "same_frame_identity_collision_or_duplicate"
        else:
            res["group_id"] = g
            res["identity_reason"] = "anchor_track_vote"
    return results


def select_propagation_anchor(
    target_frame: int,
    target_boxes: Sequence[dict[str, Any]],
    final_gids: Sequence[int | None],
    anchors_data: dict[int, dict[str, Any]],
    *,
    max_gap: int = MAX_GAP_FRAMES,
    min_box_iou: float = MIN_BOX_IOU,
    max_pair_diff: float = MAX_PAIR_OVERLAP_DIFF,
) -> tuple[int | None, dict[str, Any]]:
    """选择最近且几何/遮挡布局一致的关键帧；不满足则拒绝传播。"""
    gid_to_idx = {g: i for i, g in enumerate(final_gids) if isinstance(g, int) and not isinstance(g, bool)}
    evidence: dict[str, Any] = {
        "selected_anchor_frame": None,
        "gap_frames": None,
        "reason": None,
        "box_ious": {},
        "pair_diff": None,
    }
    if not gid_to_idx:
        evidence["reason"] = "no_known_target_identity"
        return None, evidence
    candidates = sorted(anchors_data, key=lambda a: (abs(a - target_frame), a))
    any_within_gap = False
    for anchor_frame in candidates:
        gap = abs(anchor_frame - target_frame)
        if gap > max_gap:
            continue
        any_within_gap = True
        anchor = anchors_data[anchor_frame]
        anchor_by_gid = {s["group_id"]: s for s in anchor["shapes"]}
        box_ious: dict[str, float] = {}
        layout_ok = True
        for g, ti in gid_to_idx.items():
            if g not in anchor_by_gid:
                layout_ok = False
                evidence["reason"] = f"anchor_missing_gid_{g}"
                break
            ov = _iou(target_boxes[ti]["bbox"], anchor_by_gid[g]["bbox"])
            box_ious[str(g)] = round(ov, 4)
            if ov < min_box_iou:
                layout_ok = False
                evidence["reason"] = f"box_iou_below_threshold_gid_{g}"
                break
        if layout_ok:
            gids = sorted(gid_to_idx)
            max_diff = 0.0
            for ai in range(len(gids)):
                for bi in range(ai + 1, len(gids)):
                    ga, gb = gids[ai], gids[bi]
                    if ga not in anchor_by_gid or gb not in anchor_by_gid:
                        continue
                    ft = _overlap_fraction(target_boxes[gid_to_idx[ga]]["bbox"], target_boxes[gid_to_idx[gb]]["bbox"])
                    fa = _overlap_fraction(anchor_by_gid[ga]["bbox"], anchor_by_gid[gb]["bbox"])
                    diff = abs(ft - fa)
                    if diff > max_diff:
                        max_diff = diff
                    if diff > max_pair_diff:
                        layout_ok = False
                        evidence["reason"] = f"overlap_geometry_changed_gids_{ga}_{gb}"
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
    if not any_within_gap:
        evidence["reason"] = f"no_anchor_within_max_gap_{max_gap}"
    return None, evidence


def _occ_references_valid(
    occluded_by: str | list[str] | None,
    final_gids: Sequence[int | None],
    own_gid: int | None,
) -> bool:
    if occluded_by is None or occluded_by == "unknown":
        return True
    values = occluded_by if isinstance(occluded_by, list) else [occluded_by]
    present = {g for g in final_gids if isinstance(g, int) and not isinstance(g, bool)}
    for item in values:
        if item == "other":
            continue
        if not isinstance(item, str) or not item.startswith("cat_") or not item[4:].isdigit():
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
    max_gap: int = MAX_GAP_FRAMES,
    min_box_iou: float = MIN_BOX_IOU,
    max_pair_diff: float = MAX_PAIR_OVERLAP_DIFF,
) -> dict[str, Any]:
    identities = predict_target_identities(
        frame_index, target_boxes, tracking, track_to_gid, prefilled_gids=prefilled_gids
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
    boxes_out: list[dict[str, Any]] = []
    anchor_shapes = {s["group_id"]: s for s in anchors_data[anchor_frame]["shapes"]} if anchor_frame is not None else {}
    for i, identity in enumerate(identities):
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
        if gid is not None and anchor_frame is not None and gid in anchor_shapes:
            ash = anchor_shapes[gid]
            if ash["visibility"] is not None:
                result["visibility_propagated"] = True
                result["visibility_candidate"] = ash["visibility"]
                result["visibility_reason"] = "propagated_from_keyframe"
            else:
                result["visibility_reason"] = "anchor_visibility_missing"
            anchor_occ = ash["occluded_by"]
            if _occ_references_valid(anchor_occ, final_gids, gid):
                result["occluded_by_propagated"] = True
                result["occluded_by_candidate"] = anchor_occ
                result["occluded_by_reason"] = "propagated_from_keyframe"
            else:
                result["occluded_by_reason"] = "anchor_occluder_identity_unavailable_or_self_ref"
        elif gid is None:
            result["visibility_reason"] = f"identity_unknown:{identity['identity_reason']}"
            result["occluded_by_reason"] = f"identity_unknown:{identity['identity_reason']}"
        elif anchor_frame is None:
            result["visibility_reason"] = anchor_evidence["reason"]
            result["occluded_by_reason"] = anchor_evidence["reason"]
        boxes_out.append(result)
    image_flag_propagated = False
    image_flag_candidate = None
    if anchor_frame is not None:
        image_flag_candidate = anchors_data[anchor_frame]["image_flag"]
        image_flag_propagated = image_flag_candidate is not None
    return {
        "frame_index": frame_index,
        "anchor_frame": anchor_frame,
        "anchor_evidence": anchor_evidence,
        "final_gids": final_gids,
        "boxes": boxes_out,
        "image_flag_propagated": image_flag_propagated,
        "image_flag_candidate": image_flag_candidate,
        "image_flag_reason": anchor_evidence["reason"],
    }


def load_eating_records(
    batch_dir: Path = BATCH_DIR,
    *,
    key: str = EATING_KEY,
) -> dict[int, EatingFrameRecord]:
    images_dir = batch_dir / key / "images"
    if not images_dir.is_dir():
        raise PropagationError(f"工作目录不存在: {images_dir}")
    records: dict[int, EatingFrameRecord] = {}
    for path in sorted(images_dir.glob("*.json")):
        parts = path.stem.rsplit("_", 1)
        if len(parts) != 2 or not parts[1].isdigit():
            continue
        fi = int(parts[1])
        data = json.loads(path.read_text(encoding="utf-8"))
        state = classify_frame_state(data)["state"]
        records[fi] = EatingFrameRecord(
            frame_index=fi,
            filename=path.stem + ".png",
            path=path,
            data=data,
            state=state,
        )
    return records


def _anchors_data_from_records(
    records: dict[int, EatingFrameRecord], anchor_frames: Sequence[int]
) -> dict[int, dict[str, Any]]:
    result = {}
    for fi in anchor_frames:
        rec = frame_attr_record(records[fi].data)
        result[fi] = rec
    return result


def _norm_occ(value: Any) -> Any:
    if isinstance(value, list):
        return sorted(value)
    return value


def compute_metrics(
    predictions_by_frame: dict[int, dict[str, Any]],
    human_attrs_by_frame: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    """对比目标帧预测与人工最终属性（在预测完成后单独调用）。"""
    counts = {
        "group_id": {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0},
        "visibility": {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0},
        "occluded_by": {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0},
        "image_flag": {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0},
    }
    errors: list[dict[str, Any]] = []
    per_frame: list[dict[str, Any]] = []
    for fi in sorted(predictions_by_frame):
        pred = predictions_by_frame[fi]
        human = human_attrs_by_frame[fi]
        frame_rec: dict[str, Any] = {
            "frame_index": fi,
            "anchor_frame": pred["anchor_frame"],
            "boxes": [],
            "image_flag": {},
        }
        for i, pb in enumerate(pred["boxes"]):
            hb = human["shapes"][i]
            box_rec: dict[str, Any] = {"index": i}
            for field, pval, hval in [
                ("group_id", pb["group_id"], hb["group_id"]),
                ("visibility", pb["visibility_candidate"] if pb["visibility_propagated"] else None, hb["visibility"]),
                (
                    "occluded_by",
                    pb["occluded_by_candidate"] if pb["occluded_by_propagated"] else None,
                    hb["occluded_by"],
                ),
            ]:
                # group_id 的已知值以 int 判断；visibility/occluded_by 的已知状态由 propagated 标记
                if field == "group_id":
                    known = pval is not None
                elif field == "visibility":
                    known = bool(pb["visibility_propagated"])
                else:
                    known = bool(pb["occluded_by_propagated"])
                counts[field]["total"] += 1
                if not known:
                    counts[field]["unknown"] += 1
                    box_rec[field] = {"pred": None, "human": hval, "status": "unknown"}
                elif (pval == hval) if field != "occluded_by" else (_norm_occ(pval) == _norm_occ(hval)):
                    counts[field]["known"] += 1
                    counts[field]["correct"] += 1
                    box_rec[field] = {"pred": pval, "human": hval, "status": "correct"}
                else:
                    counts[field]["known"] += 1
                    counts[field]["wrong"] += 1
                    box_rec[field] = {"pred": pval, "human": hval, "status": "wrong"}
                    errors.append({"frame_index": fi, "shape_index": i, "field": field, "pred": pval, "human": hval})
            frame_rec["boxes"].append(box_rec)
        counts["image_flag"]["total"] += 1
        pimg = pred["image_flag_candidate"] if pred["image_flag_propagated"] else None
        himg = human["image_flag"]
        if not pred["image_flag_propagated"]:
            counts["image_flag"]["unknown"] += 1
            frame_rec["image_flag"] = {"pred": None, "human": himg, "status": "unknown"}
        elif pimg == himg:
            counts["image_flag"]["known"] += 1
            counts["image_flag"]["correct"] += 1
            frame_rec["image_flag"] = {"pred": pimg, "human": himg, "status": "correct"}
        else:
            counts["image_flag"]["known"] += 1
            counts["image_flag"]["wrong"] += 1
            frame_rec["image_flag"] = {"pred": pimg, "human": himg, "status": "wrong"}
            errors.append({"frame_index": fi, "shape_index": None, "field": "image_flag", "pred": pimg, "human": himg})
        per_frame.append(frame_rec)
    for field, c in counts.items():
        c["coverage"] = round(c["known"] / c["total"], 4) if c["total"] else None
        c["accuracy_known"] = round(c["correct"] / c["known"], 4) if c["known"] else None
        c["accuracy_all"] = round(c["correct"] / c["total"], 4) if c["total"] else None
    total_fields = sum(c["total"] for c in counts.values())
    correct_fields = sum(c["correct"] for c in counts.values())
    wrong_fields = sum(c["wrong"] for c in counts.values())
    unknown_fields = sum(c["unknown"] for c in counts.values())
    return {
        "fields": counts,
        "total_fields": total_fields,
        "correct_fields": correct_fields,
        "wrong_fields": wrong_fields,
        "unknown_fields": unknown_fields,
        "needs_human_modification": total_fields - correct_fields,
        "errors": errors,
        "per_frame": per_frame,
    }


def _b15_baseline_metrics(
    records: dict[int, EatingFrameRecord],
    tracking: VideoTracking,
    blocks: Sequence[tuple[str, list[int]]],
    complete_frames: Sequence[int],
) -> dict[str, Any]:
    """在相同 26 帧/连续 fold/人工修正框上重新运行 B1.5 规则，作人工填写量对比基线。"""
    from scripts.smart_attribute_preannotate import predict_frame_attributes

    total_counts = {
        "group_id": {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0},
        "visibility": {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0},
        "occluded_by": {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0},
        "image_flag": {"total": 0, "known": 0, "correct": 0, "wrong": 0, "unknown": 0},
    }
    for _name, block in blocks:
        anchors = [fi for fi in complete_frames if fi not in block]
        anchor_map = build_anchor_track_map({fi: records[fi].data for fi in anchors}, anchors, tracking)
        for fi in block:
            boxes = read_boxes_only(records[fi].path)
            pred = predict_frame_attributes(
                fi, 2560, 1440, boxes, tracking, anchor_map["track_to_group_id"], image_bgr=None
            )
            human = frame_attr_record(records[fi].data)
            for i, pb in enumerate(pred["boxes"]):
                hb = human["shapes"][i]
                vals = [
                    ("group_id", pb["group_id_candidate"], hb["group_id"], pb["group_id_candidate"] is not None),
                    ("visibility", pb["visibility"], hb["visibility"], pb["visibility"] != "unknown"),
                    ("occluded_by", pb["occluded_by"], hb["occluded_by"], pb["occluded_by"] != "unknown"),
                ]
                for field, pv, hv, known in vals:
                    c = total_counts[field]
                    c["total"] += 1
                    if not known:
                        c["unknown"] += 1
                    else:
                        c["known"] += 1
                        if (pv == hv) if field != "occluded_by" else (_norm_occ(pv) == _norm_occ(hv)):
                            c["correct"] += 1
                        else:
                            c["wrong"] += 1
            c = total_counts["image_flag"]
            c["total"] += 1
            pimg = pred["image_occlusion_level"]
            himg = human["image_flag"]
            if pimg == "unknown":
                c["unknown"] += 1
            else:
                c["known"] += 1
                if pimg == himg:
                    c["correct"] += 1
                else:
                    c["wrong"] += 1
    for c in total_counts.values():
        c["coverage"] = round(c["known"] / c["total"], 4) if c["total"] else None
        c["accuracy_known"] = round(c["correct"] / c["known"], 4) if c["known"] else None
    total = sum(c["total"] for c in total_counts.values())
    correct = sum(c["correct"] for c in total_counts.values())
    return {
        "note": "B1.5 规则在相同 26 张完整人工帧（人工修正框）、相同连续 fold 留出与锚点条件下的重算结果，用于人工填写量对比；不是 B1.5 原始 AI 框验证结果",
        "fields": total_counts,
        "total_fields": total,
        "correct_fields": correct,
        "needs_human_modification": total - correct,
        "wrong_fields": sum(c["wrong"] for c in total_counts.values()),
        "unknown_fields": sum(c["unknown"] for c in total_counts.values()),
    }


def run_validation(output_dir: Path, *, batch_dir: Path = BATCH_DIR) -> dict[str, Any]:
    config = load_tracking_config(DEFAULT_CONFIG_PATH)
    verify_official_model(config, DEFAULT_CONFIG_PATH)
    _ensure_new_dir(output_dir)
    records = load_eating_records(batch_dir)
    complete_frames = sorted(fi for fi, rec in records.items() if rec.state in {"reviewed", "human_complete"})
    partial_frames = sorted(fi for fi, rec in records.items() if rec.state == "partial_human")
    expected_complete = sorted(fi for _n, b in HOLDOUT_BLOCKS for fi in b)
    if complete_frames != expected_complete:
        raise PropagationError(f"Eating 完整关键帧与预期 26 帧不一致: actual={complete_frames}")
    meta = json.loads((OCCLUSION_STUDY_DIR / "metadata" / f"{EATING_KEY}.json").read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    tracking = track_full_video(EATING_KEY, Path(meta["video_path"]), config)
    tracking_elapsed = tracking.elapsed_seconds
    fold_results: list[dict[str, Any]] = []
    all_predictions: dict[int, dict[str, Any]] = {}
    for name, block in HOLDOUT_BLOCKS:
        # 关键点：留出 block 的帧既不作为锚点输入，也不在此阶段读取其人工属性
        anchors = [fi for fi in complete_frames if fi not in block]
        anchor_map = build_anchor_track_map({fi: records[fi].data for fi in anchors}, anchors, tracking)
        anchors_data = _anchors_data_from_records({fi: records[fi] for fi in anchors}, anchors)
        fold_predictions: dict[int, dict[str, Any]] = {}
        for fi in block:
            target_boxes = read_boxes_only(records[fi].path)
            fold_predictions[fi] = propagate_frame_attributes(
                fi, target_boxes, tracking, anchor_map["track_to_group_id"], anchors_data
            )
            all_predictions[fi] = fold_predictions[fi]
        # 预测完成后才读取该块人工最终属性用于评估
        human_attrs = {fi: frame_attr_record(records[fi].data) for fi in block}
        fold_metrics = compute_metrics(fold_predictions, human_attrs)
        fold_results.append(
            {
                "fold": name,
                "holdout_frames": block,
                "validation_frames_excluded_from_anchors": block,
                "anchor_frames_provided": anchors,
                "anchor_frames_count": len(anchor_map["anchor_frames_used"]),
                "validation_attributes_read_during_prediction": False,
                "anchor_track_to_gid": {str(k): v for k, v in anchor_map["track_to_group_id"].items()},
                "track_mapping": {
                    "track_to_group_id": anchor_map["track_to_group_id"],
                    "anchor_frames_used": anchor_map["anchor_frames_used"],
                    "unmatched_anchor_shapes": anchor_map["unmatched_anchor_shapes"],
                },
                "metrics": fold_metrics,
            }
        )
    human_attrs_all = {fi: frame_attr_record(records[fi].data) for fi in complete_frames}
    overall = compute_metrics(all_predictions, human_attrs_all)
    b15_baseline = _b15_baseline_metrics(records, tracking, HOLDOUT_BLOCKS, complete_frames)
    elapsed_total = time.perf_counter() - t0
    validation = {
        "schema_version": "1.0",
        "stage": "B1.6",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "validate",
        "tool": "scripts/propagate_eating_attributes.py",
        "not_ground_truth": True,
        "method": {
            "description": "Eating 26 张完整人工标注按连续时间段分成 7 个 block 逐一留出；每次仅用其余关键帧作为身份锚点；预测目标帧时只读取 bbox 坐标，不读取其人工属性/身份；预测完成后才读取人工最终属性对比。",
            "blocks": [{"name": n, "frames": b} for n, b in HOLDOUT_BLOCKS],
            "max_gap_frames": MAX_GAP_FRAMES,
            "min_box_iou": MIN_BOX_IOU,
            "max_pair_overlap_diff": MAX_PAIR_OVERLAP_DIFF,
            "min_anchor_iou": MIN_ANCHOR_IOU,
            "evaluated_input_boxes": "human-corrected bboxes from current preannotation_batch/eating/images (NOT original AI boxes)",
            "identity_direction": "by track_id mapping from non-validation complete keyframes; duplicate same-frame identities cleared to unknown",
            "attribute_propagation": "nearest complete keyframe within max_gap and layout check; propagate visibility/occluded_by/image flag; no distant unconditional copy; occluder reference validation prevents self/dangling",
        },
        "current_progress": {
            "complete_keyframes": complete_frames,
            "partial_frames": partial_frames,
            "complete_count": len(complete_frames),
            "partial_count": len(partial_frames),
        },
        "tracking": {
            "video_key": EATING_KEY,
            "frame_count": tracking.frame_count,
            "elapsed_seconds": round(tracking_elapsed, 3),
            "track_ids": list(tracking.track_ids),
        },
        "folds": fold_results,
        "overall_metrics": overall,
        "b15_baseline_on_same_human_boxes": b15_baseline,
        "comparison_vs_b15": {
            "correct_fields_b16": overall["correct_fields"],
            "correct_fields_b15": b15_baseline["correct_fields"],
            "correct_fields_gain": overall["correct_fields"] - b15_baseline["correct_fields"],
            "manual_fields_b16": overall["needs_human_modification"],
            "manual_fields_b15": b15_baseline["needs_human_modification"],
            "manual_fields_reduction": b15_baseline["needs_human_modification"] - overall["needs_human_modification"],
            "wrong_fields_b16": overall["wrong_fields"],
            "wrong_fields_b15": b15_baseline["wrong_fields"],
            "unknown_fields_b16": overall["unknown_fields"],
            "unknown_fields_b15": b15_baseline["unknown_fields"],
        },
        "elapsed_seconds": round(elapsed_total, 3),
    }
    output_dir.mkdir(parents=True, exist_ok=False)
    _write_json_exclusive(output_dir / "validation_metrics.json", validation)
    return validation


# ---------------------------------------------------------------------------
# 部分人工标注受保护补全
# ---------------------------------------------------------------------------
def merge_propagated_partial_frame(
    source: dict[str, Any], propagated: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """保护全部人工字段/bbox；只填缺失字段；未传播字段保持 unfilled；有 AI 新增属性则 checked=false。"""
    merged = copy.deepcopy(source)
    shapes = merged.get("shapes", [])
    if len(shapes) != len(propagated["boxes"]):
        raise PropagationError("传播结果与目标 shape 数量不一致")
    before = _human_snapshot(source)
    shape_sources: list[dict[str, Any]] = []
    ai_added = False
    for idx, (shape, pb) in enumerate(zip(shapes, propagated["boxes"])):
        orig_state = _shape_flag_state(source["shapes"][idx])
        src_rec: dict[str, Any] = {
            "index": idx,
            "sources": {},
            "propagated_values": {},
            "reasons": {},
            "anchor_frame": propagated["anchor_frame"],
            "gap_frames": propagated["anchor_evidence"].get("gap_frames"),
        }
        flags = dict(shape.get("flags") or {key: False for key in LABEL_FLAG_KEYS})
        for key in LABEL_FLAG_KEYS:
            flags.setdefault(key, False)
        shape_ai_added = False
        # group_id
        if orig_state["group_id_filled"]:
            src_rec["sources"]["group_id"] = "human"
        else:
            final_gid = propagated["final_gids"][idx]
            if final_gid is not None:
                shape["group_id"] = final_gid
                src_rec["sources"]["group_id"] = "ai_candidate"
                src_rec["propagated_values"]["group_id"] = f"cat_{final_gid:02d}"
                ai_added = True
                shape_ai_added = True
            else:
                src_rec["sources"]["group_id"] = "unfilled"
                src_rec["reasons"]["group_id"] = pb.get("identity_reason")
        # visibility（只要存在任意人工激活项即视为人工字段，不覆盖）
        vis_active = [k for k in VISIBILITY_FLAG_KEYS if (source["shapes"][idx].get("flags") or {}).get(k) is True]
        if orig_state["visibility_filled"] or vis_active:
            src_rec["sources"]["visibility"] = "human"
        elif pb.get("visibility_propagated") and pb.get("visibility_candidate") in {
            "visible",
            "partial",
            "heavy",
            "unknown",
        }:
            vis = pb["visibility_candidate"]
            for key in VISIBILITY_FLAG_KEYS:
                flags[key] = False
            flags[f"visibility_{vis}"] = True
            src_rec["sources"]["visibility"] = "ai_candidate"
            src_rec["propagated_values"]["visibility"] = vis
            src_rec["reasons"]["visibility"] = "propagated_from_keyframe"
            ai_added = True
            shape_ai_added = True
        else:
            src_rec["sources"]["visibility"] = "unfilled"
            src_rec["reasons"]["visibility"] = pb.get("visibility_reason")
        # occluded_by
        if orig_state["occluded_by_filled"]:
            src_rec["sources"]["occluded_by"] = "human"
        elif pb.get("occluded_by_propagated"):
            occ_value = pb.get("occluded_by_candidate")
            try:
                occ_flags = occluded_by_flags_from_value(occ_value)
            except Exception:
                occ_flags = None
            if occ_flags is not None and _occ_references_valid(
                occ_value, propagated["final_gids"], propagated["final_gids"][idx]
            ):
                for key in OCCLUDED_BY_FLAG_KEYS:
                    flags[key] = False
                for key in occ_flags:
                    flags[key] = True
                src_rec["sources"]["occluded_by"] = "ai_candidate"
                src_rec["propagated_values"]["occluded_by"] = occ_value
                src_rec["reasons"]["occluded_by"] = "propagated_from_keyframe"
                ai_added = True
                shape_ai_added = True
            else:
                src_rec["sources"]["occluded_by"] = "unfilled"
                src_rec["reasons"]["occluded_by"] = "occluder_reference_invalid"
        else:
            src_rec["sources"]["occluded_by"] = "unfilled"
            src_rec["reasons"]["occluded_by"] = pb.get("occluded_by_reason")
        shape["flags"] = flags
        if shape_ai_added and shape.get("review_status") not in (None, "pending"):
            raise PropagationError(f"AI 新增属性的 shape[{idx}] 原 review_status 非 pending，拒绝继续")
        shape["review_status"] = shape.get("review_status", "pending")
        shape_sources.append(src_rec)
    # Image Flags
    frame_flags = dict(merged.get("flags") or {key: False for key in IMAGE_FLAG_KEYS})
    for key in IMAGE_FLAG_KEYS:
        frame_flags.setdefault(key, False)
    human_image_active = [k for k in IMAGE_FLAG_KEYS if (source.get("flags") or {}).get(k) is True]
    frame_source: dict[str, Any] = {"original_checked": source.get("checked")}
    if human_image_active:
        frame_source["occlusion_level"] = "human"
    elif propagated.get("image_flag_propagated") and propagated.get("image_flag_candidate") in {
        "none",
        "low",
        "medium",
        "high",
        "unknown",
    }:
        flag = propagated["image_flag_candidate"]
        for key in IMAGE_FLAG_KEYS:
            frame_flags[key] = False
        frame_flags[f"occlusion_{flag}"] = True
        frame_source["occlusion_level"] = "ai_candidate"
        frame_source["occlusion_level_candidate"] = flag
        ai_added = True
    else:
        frame_source["occlusion_level"] = "unfilled"
        frame_source["occlusion_level_reason"] = propagated.get("image_flag_reason")
    merged["flags"] = frame_flags
    if ai_added:
        merged["checked"] = False
    frame_source["new_checked"] = merged.get("checked")
    sources = {
        "frame": frame_source,
        "shapes": shape_sources,
        "anchor_frame": propagated["anchor_frame"],
        "anchor_evidence": propagated["anchor_evidence"],
        "ai_added": ai_added,
        "human_fields_preserved": True,
    }
    after = _human_snapshot(merged)
    # 人工字段保护校验
    for idx, (b, a) in enumerate(zip(before["shapes"], after["shapes"])):
        for field in (
            "points",
            "score",
            "description",
            "difficult",
            "attributes",
            "shape_type",
            "label",
            "review_status",
        ):
            if b[field] != a[field]:
                raise PropagationError(f"合并后人工字段 {field} 被改变: shape[{idx}]")
        if b["group_id"] is not None and a["group_id"] != b["group_id"]:
            raise PropagationError(f"合并后人工 group_id 被改变: shape[{idx}]")
        if b["visibility_active"] is not None and a["visibility_active"] != b["visibility_active"]:
            raise PropagationError(f"合并后人工 visibility 被改变: shape[{idx}]")
        if b["occluded_by_active"] is not None and a["occluded_by_active"] != b["occluded_by_active"]:
            raise PropagationError(f"合并后人工 occluded_by 被改变: shape[{idx}]")
    if before["image_active"] is not None and after["image_active"] != before["image_active"]:
        raise PropagationError("合并后人工 Image Flags 被改变")
    if before["description"] != after["description"]:
        raise PropagationError("合并后图片 description 被改变")
    return merged, sources


def verify_source_backup(batch_dir: Path, backup_manifest_path: Path) -> dict[str, Any]:
    if not backup_manifest_path.is_file():
        raise PropagationError(f"备份 manifest 不存在: {backup_manifest_path}")
    manifest = json.loads(backup_manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files")
    if not isinstance(files, list) or len(files) != 143:
        raise PropagationError("备份 manifest 文件数不是 143")
    changed = []
    for item in files:
        p = Path(item["source_path"])
        if not p.is_file() or _sha256_file(p) != item["source_sha256"]:
            changed.append(str(p))
    if changed:
        raise PropagationError(f"当前 preannotation_batch 与 B1.6 备份不一致，拒绝继续: {changed[:5]}")
    return {
        "manifest": str(backup_manifest_path),
        "manifest_sha256": _sha256_file(backup_manifest_path),
        "total_files": len(files),
        "all_match": True,
    }


def verify_validation_advantage(validation_metrics_path: Path) -> dict[str, Any]:
    """补全前置门槛：只有留出验证明显优于 B1.5 才允许生成候选补全结果。"""
    if not validation_metrics_path.is_file():
        raise PropagationError(f"验证指标文件不存在，拒绝补全: {validation_metrics_path}")
    payload = json.loads(validation_metrics_path.read_text(encoding="utf-8"))
    if payload.get("stage") != "B1.6" or payload.get("mode") != "validate":
        raise PropagationError("验证指标文件不是 B1.6 validate 输出，拒绝补全")
    comp = payload.get("comparison_vs_b15") or {}
    try:
        manual_b16 = int(comp["manual_fields_b16"])
        manual_b15 = int(comp["manual_fields_b15"])
        wrong_b16 = int(comp["wrong_fields_b16"])
        wrong_b15 = int(comp["wrong_fields_b15"])
        correct_b16 = int(comp["correct_fields_b16"])
        correct_b15 = int(comp["correct_fields_b15"])
    except (KeyError, TypeError, ValueError) as exc:
        raise PropagationError("验证指标缺少 compare_vs_b15 字段，拒绝补全") from exc
    passed = (
        correct_b16 > correct_b15
        and manual_b16 < manual_b15
        and manual_b16 <= manual_b15 * 0.8
        and wrong_b16 <= wrong_b15 * 0.25
    )
    gate = {
        "passed": passed,
        "criteria": "correct_fields_b16 > b15 且 manual_fields_b16 < b15 且 <= 80% b15 且 wrong_fields_b16 <= 25% b15",
        "correct_fields_b16": correct_b16,
        "correct_fields_b15": correct_b15,
        "manual_fields_b16": manual_b16,
        "manual_fields_b15": manual_b15,
        "wrong_fields_b16": wrong_b16,
        "wrong_fields_b15": wrong_b15,
        "manual_fields_reduction": manual_b15 - manual_b16,
        "manual_fields_reduction_ratio": round((manual_b15 - manual_b16) / manual_b15, 4) if manual_b15 else None,
        "validation_metrics_path": str(validation_metrics_path),
        "validation_metrics_sha256": _sha256_file(validation_metrics_path),
    }
    if not passed:
        raise PropagationError(f"传播效果未明显优于 B1.5，拒绝生成补全结果: {gate}")
    return gate


def run_completion(
    output_dir: Path,
    *,
    batch_dir: Path = BATCH_DIR,
    backup_manifest_path: Path = BACKUP_B16_DIR / "backup_manifest.json",
    validation_metrics_path: Path | None = None,
) -> dict[str, Any]:
    config = load_tracking_config(DEFAULT_CONFIG_PATH)
    verify_official_model(config, DEFAULT_CONFIG_PATH)
    _ensure_new_dir(output_dir)
    if validation_metrics_path is None:
        raise PropagationError("补全模式必须提供 --validation-metrics，以确认传播明显优于 B1.5")
    validation_gate = verify_validation_advantage(validation_metrics_path)
    verify_source_backup(batch_dir, backup_manifest_path)
    records = load_eating_records(batch_dir)
    complete_frames = sorted(fi for fi, rec in records.items() if rec.state in {"reviewed", "human_complete"})
    partial_frames = sorted(fi for fi, rec in records.items() if rec.state == "partial_human")
    expected_complete = sorted(fi for _n, b in HOLDOUT_BLOCKS for fi in b)
    if complete_frames != expected_complete:
        raise PropagationError("Eating 完整关键帧与预期不一致，拒绝补全")
    if len(partial_frames) != 22:
        raise PropagationError(f"Eating 部分人工标注帧数量不是 22: {len(partial_frames)}")
    meta = json.loads((OCCLUSION_STUDY_DIR / "metadata" / f"{EATING_KEY}.json").read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    tracking = track_full_video(EATING_KEY, Path(meta["video_path"]), config)
    anchor_map = build_anchor_track_map({fi: records[fi].data for fi in complete_frames}, complete_frames, tracking)
    anchors_data = _anchors_data_from_records(records, complete_frames)

    output_dir.mkdir(parents=True, exist_ok=False)
    images_dir = output_dir / "images"
    images_dir.mkdir()
    frame_records: list[dict[str, Any]] = []
    source_counts = {
        "group_id": defaultdict(int),
        "visibility": defaultdict(int),
        "occluded_by": defaultdict(int),
        "occlusion_level": defaultdict(int),
    }
    try:
        for fi in partial_frames:
            rec = records[fi]
            src_json = rec.path
            src_png = src_json.with_suffix(".png")
            if not src_png.is_file():
                raise PropagationError(f"缺少源图片: {src_png}")
            if _sha256_file(src_json) != next(
                item["source_sha256"]
                for item in json.loads(backup_manifest_path.read_text(encoding="utf-8"))["files"]
                if Path(item["source_path"]) == src_json
            ):
                raise PropagationError(f"源 JSON 与备份不一致: {src_json}")
            data = rec.data
            shapes = data.get("shapes", [])
            boxes = [{"bbox": bbox_of_shape(s), "score": s.get("score")} for s in shapes]
            prefilled_gids = []
            for s in shapes:
                st = _shape_flag_state(s)
                prefilled_gids.append(st["group_id"] if st["group_id_filled"] else None)
            propagated = propagate_frame_attributes(
                fi,
                boxes,
                tracking,
                anchor_map["track_to_group_id"],
                anchors_data,
                prefilled_gids=prefilled_gids,
            )
            merged, sources = merge_propagated_partial_frame(data, propagated)
            dst_png = images_dir / rec.filename
            dst_json = images_dir / f"{rec.filename.rsplit('.', 1)[0]}.json"
            if dst_png.exists() or dst_json.exists():
                raise PropagationError(f"输出文件已存在: {dst_png}")
            shutil.copy2(src_png, dst_png)
            if dst_png.read_bytes() != src_png.read_bytes():
                raise PropagationError(f"复制后图片字节不一致: {dst_png}")
            _write_json_exclusive(dst_json, merged)
            for ss in sources["shapes"]:
                for field in ("group_id", "visibility", "occluded_by"):
                    source_counts[field][ss["sources"][field]] += 1
            source_counts["occlusion_level"][sources["frame"]["occlusion_level"]] += 1
            frame_records.append(
                {
                    "frame_index": fi,
                    "filename": rec.filename,
                    "source_json": str(src_json),
                    "source_json_sha256": _sha256_file(src_json),
                    "output_json": str(dst_json),
                    "output_json_sha256": _sha256_file(dst_json),
                    "source_png_sha256": _sha256_file(src_png),
                    "output_png_sha256": _sha256_file(dst_png),
                    "output_png_identical": True,
                    "anchor_frame": propagated["anchor_frame"],
                    "anchor_evidence": propagated["anchor_evidence"],
                    "attribute_sources": sources,
                    "predictions_evidence": propagated,
                }
            )
        after_backup = verify_source_backup(batch_dir, backup_manifest_path)
        completion = {
            "schema_version": "1.0",
            "stage": "B1.6",
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "mode": "complete-eating-partial",
            "tool": "scripts/propagate_eating_attributes.py",
            "not_ground_truth": True,
            "source": "Eating current preannotation_batch (protected copy) + 26 complete human keyframes as anchors only",
            "target_frames": partial_frames,
            "keyframe_frames": complete_frames,
            "anchor_track_map": {
                "track_to_group_id": anchor_map["track_to_group_id"],
                "anchor_frames_used": anchor_map["anchor_frames_used"],
                "unmatched_anchor_shapes": anchor_map["unmatched_anchor_shapes"],
            },
            "model": {
                "weights_sha256": _sha256_file(Path(config.model_path)),
                "tracking_config_sha256": _sha256_file(DEFAULT_CONFIG_PATH),
                "conf": config.conf,
                "iou": config.iou,
                "imgsz": config.imgsz,
                "classes": list(config.classes),
                "tracker": config.tracker,
            },
            "method": {
                "max_gap_frames": MAX_GAP_FRAMES,
                "min_box_iou": MIN_BOX_IOU,
                "max_pair_overlap_diff": MAX_PAIR_OVERLAP_DIFF,
                "min_anchor_iou": MIN_ANCHOR_IOU,
                "note": "只从满足距离/bbox/遮挡布局校验的关键帧传播缺失属性；不满足保持 unfilled；人工字段与已复核帧不修改",
            },
            "validation_metrics_reference": str(validation_metrics_path),
            "validation_gate": validation_gate,
            "backup_check": after_backup,
            "tracking": {
                "frame_count": tracking.frame_count,
                "elapsed_seconds": round(tracking.elapsed_seconds, 3),
                "track_ids": list(tracking.track_ids),
            },
            "source_counts": {k: dict(v) for k, v in source_counts.items()},
            "frames": frame_records,
            "elapsed_seconds": round(time.perf_counter() - t0, 3),
        }
        _write_json_exclusive(output_dir / "propagation_manifest.json", completion)
        return completion
    except Exception:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage B1.6 Eating 人工关键帧属性传播（留出验证/受保护补全）")
    parser.add_argument("--mode", choices=["validate", "complete"], required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--source-batch", default=str(BATCH_DIR))
    parser.add_argument("--backup-manifest", default=str(BACKUP_B16_DIR / "backup_manifest.json"))
    parser.add_argument("--validation-metrics", default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    output_dir = Path(args.output_dir)
    try:
        t0 = time.perf_counter()
        if args.mode == "validate":
            result = run_validation(output_dir, batch_dir=Path(args.source_batch))
            summary = {
                "mode": "validate",
                "output_dir": str(output_dir),
                "metrics": str(output_dir / "validation_metrics.json"),
                "elapsed_seconds": round(time.perf_counter() - t0, 3),
                "overall_fields": result["overall_metrics"]["fields"],
                "wrong_fields": result["overall_metrics"]["wrong_fields"],
                "unknown_fields": result["overall_metrics"]["unknown_fields"],
                "correct_fields": result["overall_metrics"]["correct_fields"],
                "comparison_vs_b15": result["comparison_vs_b15"],
            }
        else:
            result = run_completion(
                output_dir,
                batch_dir=Path(args.source_batch),
                backup_manifest_path=Path(args.backup_manifest),
                validation_metrics_path=Path(args.validation_metrics) if args.validation_metrics else None,
            )
            summary = {
                "mode": "complete",
                "output_dir": str(output_dir),
                "images_dir": str(output_dir / "images"),
                "manifest": str(output_dir / "propagation_manifest.json"),
                "target_frames": result["target_frames"],
                "source_counts": result["source_counts"],
                "elapsed_seconds": round(time.perf_counter() - t0, 3),
                "not_ground_truth": True,
            }
    except (PropagationError, OSError, ValueError, RuntimeError, StopIteration) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
