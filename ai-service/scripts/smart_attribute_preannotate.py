"""Stage B1.5：智能属性辅助预标注（候选 Group ID / visibility / occluded_by / Image Flags）。

设计原则与边界：
- 复用现有正式 YOLO26n best.pt、正式 conf=0.35 / iou=0.7 / imgsz=640 与 ByteTrackTracker；
  对三个完整原始视频连续跟踪，再把跟踪结果映射到候选帧（不对稀疏抽帧序列做跟踪）。
- 不安装依赖、不下载模型、不重训、不修改正式配置/权重/跟踪参数。
- 环境无 SAM/SAM2 等分割模型与权重，因此遮挡/可见性使用 OpenCV 外观直方图作为辅助证据 +
  检测框空间重叠/垂直位置线索 + 连续跟踪 ID/框统计，不把检测框 IoU 单独当成真实遮挡；
  无法可靠判断时输出 unknown，不猜测。
- 候选身份由“连续跟踪 track_id -> 人工锚点 group_id 投票”得到；锚点只来自当前 batch 中
  非验证样本的人工填写 group_id（验证样本 5 帧严格排除）；无锚点/冲突/未匹配的 track 为 unknown；
  不把 track_id 直接当人工身份编号。
- `--mode validation`：为 5 张已人工试标的验证样本，基于其**原始 AI 预测框**（来自
  preannotation_trial/preannotation_manifest.json）在独立目录生成候选属性预标注；预测阶段不读取
  这 5 张图的人工最终标注（人工答案只在后续评估步骤使用）。
- `--mode protect-merge`：严格保护当前 preannotation_batch 中的人工标注：
    已复核/完整人工帧原样复制；部分人工帧保留全部人工字段与人工 bbox，仅对尚未填写的属性补充
    AI 候选（显式 unknown 也视为人工已填，不覆盖）；完全未标注帧原样复制、属性保持尚未填写
    （本阶段验证效果有限，不强行批量填充）；每项属性来源写入 merge_manifest。
- 所有输出均为独立新目录；不覆盖 preannotation_batch / preannotation_trial / xanylabeling_trial /
  正式空白模板；所有候选值 checked=false、review_status=pending（完整人工复核帧除外，原样保留）。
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
from typing import Any, Callable, Sequence

import cv2
import numpy as np

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from app.tracker import ByteTrackTracker  # noqa: E402
from app.tracking_main import DEFAULT_CONFIG_PATH, TrackingConfig, load_tracking_config  # noqa: E402
from app.video_reader import VideoReader  # noqa: E402
from scripts.preannotate_occlusion_frames import (  # noqa: E402
    IMAGE_FLAG_KEYS,
    LABEL_FLAG_KEYS,
    OCCLUSION_STUDY_DIR,
    verify_official_model,
)

BATCH_DIR = AI_SERVICE_ROOT / "outputs" / "preannotation_batch"
TRIAL_DIR = AI_SERVICE_ROOT / "outputs" / "preannotation_trial"
BACKUP_DIR = AI_SERVICE_ROOT / "outputs" / "preannotation_batch_backup_b15"
NATIVE_VERSION = "4.3.5"

VISIBILITY_FLAG_KEYS = [k for k in LABEL_FLAG_KEYS if k.startswith("visibility_")]
OCCLUDED_BY_FLAG_KEYS = [k for k in LABEL_FLAG_KEYS if k.startswith("occluded_by_")]
OCCLUDED_BY_SOURCE_FLAG_KEYS = [
    k for k in OCCLUDED_BY_FLAG_KEYS if k not in {"occluded_by_none", "occluded_by_unknown"}
]

# 独立验证样本（5 张 AI 辅助试标）；预测时绝不读取其人工属性，也不作为身份锚点
VALIDATION_SPECS = [
    ("Multiple_cats", 88, "Multiple_cats_frame_000088.png"),
    ("partially_blocked", 55, "Multiple_cats_are_partially_blocked_frame_000055.png"),
    ("partially_blocked", 141, "Multiple_cats_are_partially_blocked_frame_000141.png"),
    ("eating", 129, "Multiple_cats_are_eating_frame_000129.png"),
    ("eating", 249, "Multiple_cats_are_eating_frame_000249.png"),
]
VALIDATION_FRAMES: dict[str, set[int]] = defaultdict(set)
for _key, _fi, _ in VALIDATION_SPECS:
    VALIDATION_FRAMES[_key].add(_fi)


class SmartPreannotationError(ValueError):
    """输入/保护规则不满足。"""


@dataclass(frozen=True)
class VideoTracking:
    video_key: str
    video_path: Path
    frame_count: int
    frames: dict[int, list[dict[str, Any]]]
    elapsed_seconds: float
    track_ids: tuple[int, ...]


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_exclusive(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


def _ensure_new_dir(path: Path) -> None:
    if path.exists():
        raise SmartPreannotationError(f"输出目录已存在，拒绝覆盖: {path}")
    study = OCCLUSION_STUDY_DIR.resolve()
    resolved = path.resolve()
    if resolved == study or study in resolved.parents:
        raise SmartPreannotationError(f"输出目录不能位于 occlusion_study 内: {path}")


def bbox_of_points(points: Sequence[Sequence[float]]) -> list[float]:
    return [
        float(min(p[0] for p in points)),
        float(min(p[1] for p in points)),
        float(max(p[0] for p in points)),
        float(max(p[1] for p in points)),
    ]


def bbox_of_shape(shape: dict[str, Any]) -> list[float]:
    return bbox_of_points(shape["points"])


def _rect_points(bbox: Sequence[float]) -> list[list[float]]:
    x1, y1, x2, y2 = (float(v) for v in bbox)
    return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def _inter_rect(a: Sequence[float], b: Sequence[float]) -> list[float] | None:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    return None if x2 <= x1 or y2 <= y1 else [x1, y1, x2, y2]


def _area(rect: Sequence[float]) -> float:
    return max(0.0, rect[2] - rect[0]) * max(0.0, rect[3] - rect[1])


def _iou(a: Sequence[float], b: Sequence[float]) -> float:
    inter = _inter_rect(a, b)
    if inter is None:
        return 0.0
    ia = _area(inter)
    return ia / (_area(a) + _area(b) - ia) if (_area(a) + _area(b) - ia) > 0 else 0.0


def _union_area(rects: Sequence[Sequence[float]]) -> float:
    if not rects:
        return 0.0
    xs = sorted({float(r[0]) for r in rects} | {float(r[2]) for r in rects})
    ys = sorted({float(r[1]) for r in rects} | {float(r[3]) for r in rects})
    total = 0.0
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            cx, cy = (xs[i] + xs[i + 1]) / 2.0, (ys[j] + ys[j + 1]) / 2.0
            if any(r[0] <= cx <= r[2] and r[1] <= cy <= r[3] for r in rects):
                total += (xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j])
    return total


def _lab_hist(image_bgr: np.ndarray, box: Sequence[float], exclude: Sequence[float] | None = None) -> np.ndarray | None:
    h, w = image_bgr.shape[:2]
    x1, y1 = max(0, int(round(box[0]))), max(0, int(round(box[1])))
    x2, y2 = min(w, int(round(box[2]))), min(h, int(round(box[3])))
    if x2 <= x1 or y2 <= y1:
        return None
    lab = cv2.cvtColor(image_bgr[y1:y2, x1:x2], cv2.COLOR_BGR2LAB)
    mask = np.ones(lab.shape[:2], dtype=np.uint8)
    if exclude is not None:
        ex1 = max(x1, int(round(exclude[0]))) - x1
        ey1 = max(y1, int(round(exclude[1]))) - y1
        ex2 = min(x2, int(round(exclude[2]))) - x1
        ey2 = min(y2, int(round(exclude[3]))) - y1
        if ex2 > ex1 and ey2 > ey1:
            mask[ey1:ey2, ex1:ex2] = 0
    pixels = lab[mask > 0]
    if pixels.size == 0:
        return None
    q = np.clip((pixels // 32).astype(np.int32), 0, 7)
    idx = q[:, 0] * 64 + q[:, 1] * 8 + q[:, 2]
    hist = np.bincount(idx, minlength=512).astype(np.float32)
    s = hist.sum()
    return hist / s if s > 0 else None


def _bhattacharyya(h1: np.ndarray | None, h2: np.ndarray | None) -> float | None:
    if h1 is None or h2 is None:
        return None
    return float(cv2.compareHist(h1.reshape(-1, 1), h2.reshape(-1, 1), cv2.HISTCMP_BHATTACHARYYA))


# ---------------------------------------------------------------------------
# 全视频连续跟踪
# ---------------------------------------------------------------------------
def track_full_video(
    video_key: str,
    video_path: Path,
    config: TrackingConfig,
    *,
    tracker_factory: Callable[..., ByteTrackTracker] = ByteTrackTracker,
    reader_factory: Callable[[Path], VideoReader] = VideoReader,
    frame_limit: int | None = None,
) -> VideoTracking:
    """对完整原视频逐帧执行现有 Detector/ByteTrack 跟踪（只读），返回每帧检测与 track_id。"""
    tracker = tracker_factory(
        weights=config.model_path,
        device=config.device,
        imgsz=config.imgsz,
        conf=config.conf,
        iou=config.iou,
        classes=config.classes,
        tracker=config.tracker,
        max_det=20,
        min_box_px=24.0,
    )
    tracker.load()
    t0 = time.perf_counter()
    frames: dict[int, list[dict[str, Any]]] = {}
    frame_index = 0
    reader = reader_factory(video_path)
    try:
        for frame in reader.frames():
            frame_index += 1
            if frame_limit is not None and frame_index > frame_limit:
                break
            objects = tracker.track(frame)
            frames[frame_index] = [
                {
                    "track_id": int(obj.track_id) if obj.track_id is not None else None,
                    "bbox": [round(float(v), 4) for v in obj.bbox],
                    "confidence": round(float(obj.confidence), 6),
                }
                for obj in objects
            ]
    finally:
        reader.close()
    elapsed = time.perf_counter() - t0
    track_ids = sorted({int(d["track_id"]) for dets in frames.values() for d in dets if d["track_id"] is not None})
    return VideoTracking(
        video_key=video_key,
        video_path=video_path,
        frame_count=frame_index,
        frames=frames,
        elapsed_seconds=elapsed,
        track_ids=tuple(track_ids),
    )


# ---------------------------------------------------------------------------
# 人工进度分类、人工锚点
# ---------------------------------------------------------------------------
def _shape_flag_state(shape: dict[str, Any]) -> dict[str, Any]:
    flags = shape.get("flags") or {}
    vis_active = [k for k in VISIBILITY_FLAG_KEYS if flags.get(k) is True]
    occ_active = [k for k in OCCLUDED_BY_FLAG_KEYS if flags.get(k) is True]
    gid = shape.get("group_id")
    gid_filled = isinstance(gid, int) and not isinstance(gid, bool)
    return {
        "group_id_filled": gid_filled,
        "group_id": gid,
        "visibility_filled": len(vis_active) == 1,
        "visibility_active": vis_active,
        "occluded_by_filled": len(occ_active) >= 1,
        "occluded_by_active": occ_active,
        "any_attr": gid_filled or bool(vis_active) or bool(occ_active),
    }


def classify_frame_state(data: dict[str, Any]) -> dict[str, Any]:
    """按字段完整性把原生帧分类为 unannotated / partial_human / human_complete / reviewed。"""
    shapes = data.get("shapes") or []
    states = [_shape_flag_state(s) for s in shapes]
    top_flags = data.get("flags") or {}
    img_active = [k for k in IMAGE_FLAG_KEYS if top_flags.get(k) is True]
    image_filled = len(img_active) == 1
    checked = data.get("checked") is True
    any_shape_attr = any(s["any_attr"] for s in states)
    human_touched = any_shape_attr or bool(img_active) or checked
    all_gid = bool(states) and all(s["group_id_filled"] for s in states)
    all_vis = bool(states) and all(s["visibility_filled"] for s in states)
    all_occ = bool(states) and all(s["occluded_by_filled"] for s in states)
    complete = bool(states) and all_gid and all_vis and all_occ and image_filled
    if not human_touched:
        state = "unannotated"
    elif complete and checked:
        state = "reviewed"
    elif complete:
        state = "human_complete"
    else:
        state = "partial_human"
    return {
        "state": state,
        "checked": checked,
        "image_filled": image_filled,
        "image_active": img_active,
        "shape_count": len(shapes),
        "all_gid": all_gid,
        "all_vis": all_vis,
        "all_occ": all_occ,
        "human_touched": human_touched,
        "shape_states": states,
    }


def _match_box_to_track(
    box: Sequence[float], track_dets: Sequence[dict[str, Any]], *, min_iou: float = 0.45
) -> tuple[int | None, float | None]:
    scored = sorted(
        ((_iou(box, det["bbox"]), det["track_id"], det["bbox"]) for det in track_dets),
        key=lambda item: item[0],
        reverse=True,
    )
    if not scored or scored[0][1] is None:
        return None, None
    best_iou, best_tid, _ = scored[0]
    if best_iou < min_iou:
        return None, best_iou
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.05:
        return None, best_iou
    return int(best_tid), best_iou


def build_anchor_map(
    batch_dir: Path,
    trackings: dict[str, VideoTracking],
    *,
    excluded_frames: dict[str, set[int]] | None = None,
) -> dict[str, Any]:
    """从当前 batch 中人工已填 group_id 提取身份锚点（验证样本帧严格排除）。"""
    excluded_frames = excluded_frames or {}
    result: dict[str, Any] = {}
    for key in ["Multiple_cats", "partially_blocked", "eating"]:
        tracking = trackings[key]
        votes: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
        anchor_records: list[dict[str, Any]] = []
        unmatched: list[dict[str, Any]] = []
        anchor_frames: set[int] = set()
        images_dir = batch_dir / key / "images"
        if not images_dir.is_dir():
            raise SmartPreannotationError(f"工作目录不存在: {images_dir}")
        excluded = excluded_frames.get(key, set())
        for path in sorted(images_dir.glob("*.json")):
            stem_parts = path.stem.rsplit("_", 1)
            if len(stem_parts) != 2 or not stem_parts[1].isdigit():
                continue
            frame_index = int(stem_parts[1])
            if frame_index in excluded:
                continue
            data = json.loads(path.read_text(encoding="utf-8"))
            dets = tracking.frames.get(frame_index, [])
            for shape_index, shape in enumerate(data.get("shapes", [])):
                gid = shape.get("group_id")
                if not isinstance(gid, int) or isinstance(gid, bool):
                    continue
                box = bbox_of_shape(shape)
                tid, overlap = _match_box_to_track(box, dets, min_iou=0.45)
                if tid is None:
                    unmatched.append(
                        {
                            "frame_index": frame_index,
                            "shape_index": shape_index,
                            "group_id": gid,
                            "best_iou": None if overlap is None else round(overlap, 4),
                        }
                    )
                    continue
                votes[tid][gid] += 1
                anchor_frames.add(frame_index)
                anchor_records.append(
                    {
                        "frame_index": frame_index,
                        "shape_index": shape_index,
                        "group_id": gid,
                        "track_id": tid,
                        "iou": round(float(overlap or 0.0), 4),
                    }
                )
        track_to_gid: dict[int, int] = {}
        ambiguous_tracks: dict[int, dict[int, int]] = {}
        for tid, gvotes in votes.items():
            items = sorted(gvotes.items(), key=lambda kv: (-kv[1], kv[0]))
            if len(items) == 1 or items[0][1] > items[1][1]:
                track_to_gid[int(tid)] = int(items[0][0])
            else:
                ambiguous_tracks[int(tid)] = {int(g): int(c) for g, c in gvotes.items()}
        result[key] = {
            "track_to_group_id": track_to_gid,
            "votes": {str(tid): {str(g): int(c) for g, c in gvotes.items()} for tid, gvotes in votes.items()},
            "ambiguous_tracks": {
                str(tid): {str(g): int(c) for g, c in gvotes.items()} for tid, gvotes in ambiguous_tracks.items()
            },
            "anchor_frames": sorted(anchor_frames),
            "anchor_records_count": len(anchor_records),
            "unmatched_anchor_shapes": unmatched,
            "all_track_ids": list(tracking.track_ids),
            "mapped_track_ids": sorted(track_to_gid),
            "unmapped_track_ids": sorted(set(tracking.track_ids) - set(track_to_gid)),
            "anchor_samples": anchor_records[:20],
        }
    return result


# ---------------------------------------------------------------------------
# 智能属性预测核心
# ---------------------------------------------------------------------------
def _track_median_area(tracking: VideoTracking, track_id: int | None) -> float | None:
    if track_id is None:
        return None
    areas = sorted(
        _area(det["bbox"]) for dets in tracking.frames.values() for det in dets if det.get("track_id") == track_id
    )
    if not areas:
        return None
    return areas[len(areas) // 2]


def _resolve_occluded_by(
    occluder_indices: Sequence[int], gids: Sequence[int | None], own_gid: int | None
) -> str | list[str] | None:
    """解析遮挡来源；无法确定/身份缺失/自指/无遮挡返回 None / 'unknown' 或 cat 列表。"""
    if not occluder_indices:
        return None
    resolved: list[str] = []
    for idx in occluder_indices:
        og = gids[idx] if 0 <= idx < len(gids) else None
        if not isinstance(og, int) or isinstance(og, bool):
            return "unknown"
        if isinstance(own_gid, int) and og == own_gid:
            return "unknown"
        resolved.append(f"cat_{og:02d}")
    uniq = sorted(set(resolved))
    if not uniq:
        return None
    return "unknown" if len(uniq) > 1 and "unknown" in uniq else (uniq[0] if len(uniq) == 1 else uniq)


def predict_frame_attributes(
    frame_index: int,
    width: int,
    height: int,
    boxes: Sequence[dict[str, Any]],
    tracking: VideoTracking,
    track_to_gid: dict[int, int],
    *,
    image_bgr: np.ndarray | None = None,
) -> dict[str, Any]:
    """对一帧中给定的目标框预测候选属性（几何+跟踪+OpenCV 辅助证据；不确定输出 unknown）。

    boxes: [{"bbox":[x1,y1,x2,y2], "score": float|None}, ...]
    """
    track_dets = tracking.frames.get(frame_index, [])
    n = len(boxes)
    box_bboxes = [[float(v) for v in b["bbox"]] for b in boxes]
    identity_info: list[dict[str, Any]] = []
    for box in boxes:
        score = box.get("score")
        tid: int | None = None
        match_iou: float | None = None
        matched_by: str | None = None
        if score is not None:
            exact = [d for d in track_dets if abs(float(d["confidence"]) - float(score)) < 1e-6]
            if len(exact) == 1 and exact[0].get("track_id") is not None:
                tid = int(exact[0]["track_id"])
                match_iou = _iou(box["bbox"], exact[0]["bbox"])
                matched_by = "exact_score"
        if tid is None:
            tid, match_iou = _match_box_to_track(box["bbox"], track_dets, min_iou=0.45)
            if tid is not None:
                matched_by = "iou"
        gid = track_to_gid.get(tid) if tid is not None else None
        median_area = _track_median_area(tracking, tid)
        track_area_ratio = None
        if tid is not None and median_area:
            current_areas = [_area(det["bbox"]) for det in track_dets if det.get("track_id") == tid]
            if current_areas:
                track_area_ratio = round(current_areas[0] / median_area, 4)
        identity_info.append(
            {
                "track_id": tid,
                "track_match_iou": None if match_iou is None else round(float(match_iou), 4),
                "matched_by": matched_by,
                "group_id_candidate": gid,
                "identity_collision": False,
                "track_area_ratio": track_area_ratio,
            }
        )

    # 同帧身份重复（例如 ByteTrack 分段/合并框导致两个 track 都映射到同一人工编号）：
    # 不保留冲突编号，全部降为 unknown（native null），避免重复 object_id / 错误身份。
    candidate_counts: dict[int, int] = defaultdict(int)
    for info in identity_info:
        gid = info["group_id_candidate"]
        if isinstance(gid, int) and not isinstance(gid, bool):
            candidate_counts[gid] += 1
    for info in identity_info:
        gid = info["group_id_candidate"]
        if isinstance(gid, int) and candidate_counts.get(gid, 0) > 1:
            info["identity_collision"] = True
            info["group_id_candidate_before_collision"] = gid
            info["group_id_candidate"] = None

    front_of: list[set[int]] = [set() for _ in range(n)]
    ambiguous = [False] * n
    pair_evidence: list[dict[str, Any]] = []
    height_threshold = 0.02 * height
    for i in range(n):
        for j in range(i + 1, n):
            ov = _inter_rect(box_bboxes[i], box_bboxes[j])
            if ov is None:
                continue
            ai, aj = _area(box_bboxes[i]), _area(box_bboxes[j])
            frac_i = _area(ov) / ai if ai > 0 else 0.0
            frac_j = _area(ov) / aj if aj > 0 else 0.0
            if max(frac_i, frac_j) < 0.10:
                continue
            bottom_i, bottom_j = box_bboxes[i][3], box_bboxes[j][3]
            direction = None
            if bottom_i - bottom_j > height_threshold:
                direction = "i_front"
            elif bottom_j - bottom_i > height_threshold:
                direction = "j_front"
            if direction is None:
                ambiguous[i] = True
                ambiguous[j] = True
            else:
                front, behind, frac_behind = (i, j, frac_j) if direction == "i_front" else (j, i, frac_i)
                if frac_behind >= 0.10:
                    front_of[front].add(behind)
            evidence = {
                "i": i,
                "j": j,
                "overlap_fraction_i": round(frac_i, 4),
                "overlap_fraction_j": round(frac_j, 4),
                "bottom_y_i": round(bottom_i, 2),
                "bottom_y_j": round(bottom_j, 2),
                "direction_candidate": direction,
                "appearance_overlap_to_i": None,
                "appearance_overlap_to_j": None,
            }
            if image_bgr is not None:
                h_ov = _lab_hist(image_bgr, ov)
                d_i = _bhattacharyya(h_ov, _lab_hist(image_bgr, box_bboxes[i], exclude=ov))
                d_j = _bhattacharyya(h_ov, _lab_hist(image_bgr, box_bboxes[j], exclude=ov))
                evidence["appearance_overlap_to_i"] = None if d_i is None else round(d_i, 4)
                evidence["appearance_overlap_to_j"] = None if d_j is None else round(d_j, 4)
            pair_evidence.append(evidence)

    gids = [info["group_id_candidate"] for info in identity_info]
    predictions: list[dict[str, Any]] = []
    for i in range(n):
        occluder_indices = [j for j in range(n) if i in front_of[j]]
        blocked_fraction: float | None = None
        if occluder_indices:
            ov_rects = [
                rect for j in occluder_indices if (rect := _inter_rect(box_bboxes[i], box_bboxes[j])) is not None
            ]
            ai = _area(box_bboxes[i])
            blocked_fraction = _union_area(ov_rects) / ai if ai > 0 else 0.0
            if blocked_fraction >= 0.60:
                visibility = "heavy"
            elif blocked_fraction >= 0.10:
                visibility = "partial"
            else:
                visibility = "visible"
            occluded_by = _resolve_occluded_by(occluder_indices, gids, gids[i])
            confidence = "medium" if occluded_by != "unknown" else "low"
            reason = "cat_bbox_overlap_with_vertical_depth_direction"
        elif ambiguous[i]:
            visibility = "unknown"
            occluded_by = "unknown"
            confidence = "low"
            reason = "overlap_but_occlusion_direction_ambiguous"
        else:
            visibility = "visible"
            occluded_by = None
            blocked_fraction = 0.0
            confidence = "high"
            reason = "no_significant_overlap"
        predictions.append(
            {
                "index": i,
                "bbox": [round(v, 4) for v in box_bboxes[i]],
                "score": boxes[i].get("score"),
                **identity_info[i],
                "visibility": visibility,
                "visibility_reason": reason,
                "blocked_fraction": None if blocked_fraction is None else round(blocked_fraction, 4),
                "occluded_by": occluded_by,
                "occluder_indices": occluder_indices,
                "ambiguous_overlap": ambiguous[i],
                "confidence": confidence,
            }
        )

    # 帧级遮挡等级
    unknown_any = any(p["visibility"] == "unknown" or p["occluded_by"] == "unknown" for p in predictions)
    if unknown_any:
        image_flag = "unknown"
        image_reason = "some_box_attributes_unknown"
    else:
        occluded = [p for p in predictions if p["occluded_by"] is not None]
        if not occluded:
            image_flag = "none"
            image_reason = "no_external_occlusion_evidence"
        elif any(p["visibility"] == "heavy" for p in predictions):
            image_flag = "high"
            image_reason = "heavy_occlusion_candidate"
        else:
            max_blocked = max((p["blocked_fraction"] or 0.0) for p in predictions)
            n_occ = sum(
                len(p["occluded_by"]) if isinstance(p["occluded_by"], list) else 1
                for p in predictions
                if p["occluded_by"] is not None
            )
            if max_blocked >= 0.30 or n_occ >= 2:
                image_flag = "medium"
                image_reason = "moderate_or_multi_occlusion"
            else:
                image_flag = "low"
                image_reason = "single_small_occlusion"
    return {
        "frame_index": frame_index,
        "width": width,
        "height": height,
        "image_occlusion_level": image_flag,
        "image_reason": image_reason,
        "pair_evidence": pair_evidence,
        "boxes": predictions,
    }


def apply_candidate_flags(
    shape: dict[str, Any], *, visibility: str | None, occluded_by_flags: Sequence[str] | None, group_id: int | None
) -> None:
    """把候选属性写入原生 shape（只用于 AI 候选/未人工填写的字段）。"""
    shape["flags"] = {key: False for key in LABEL_FLAG_KEYS}
    if visibility is not None:
        if visibility not in {"visible", "partial", "heavy", "unknown"}:
            raise SmartPreannotationError(f"非法 visibility: {visibility!r}")
        shape["flags"][f"visibility_{visibility}"] = True
    if occluded_by_flags:
        for key in occluded_by_flags:
            if key not in OCCLUDED_BY_FLAG_KEYS:
                raise SmartPreannotationError(f"非法 occluded_by flag: {key!r}")
            shape["flags"][key] = True
    shape["group_id"] = group_id
    shape["review_status"] = "pending"


def occluded_by_flags_from_value(value: str | list[str] | None) -> list[str]:
    if value is None:
        return ["occluded_by_none"]
    if value == "unknown":
        return ["occluded_by_unknown"]
    values = value if isinstance(value, list) else [value]
    flags: list[str] = []
    for item in values:
        if item == "other":
            flags.append("occluded_by_other")
        elif isinstance(item, str) and item.startswith("cat_") and item[4:].isdigit():
            flags.append(f"occluded_by_{item}")
        else:
            raise SmartPreannotationError(f"非法 occluded_by 值: {item!r}")
    return flags


def build_native_from_predictions(
    image_filename: str,
    width: int,
    height: int,
    predictions: dict[str, Any],
) -> dict[str, Any]:
    """把原始 AI 框 + 智能候选属性写成 X-AnyLabeling v4.3.5 原生 JSON（全部 pending）。"""
    preds = predictions["boxes"]
    gids = [p.get("group_id_candidate") for p in preds]
    shapes: list[dict[str, Any]] = []
    for p in preds:
        own_gid = p.get("group_id_candidate")
        # 按预测里记录的 occluder_indices 重新基于最终候选 gid 解析，避免自指/悬空
        occluder_indices = [idx for idx in p.get("occluder_indices", []) if idx != p["index"]]
        if p.get("occluded_by") == "unknown" or p.get("visibility") == "unknown":
            occluded_by = "unknown"
        else:
            occluded_by = _resolve_occluded_by(occluder_indices, gids, own_gid)
            if p.get("occluded_by") is None:
                occluded_by = None
            elif occluded_by is None:
                occluded_by = "unknown"
        shape = {
            "review_status": "pending",
            "label": "cat",
            "score": p.get("score"),
            "points": _rect_points(p["bbox"]),
            "group_id": own_gid,
            "description": "",
            "difficult": False,
            "shape_type": "rectangle",
            "flags": {key: False for key in LABEL_FLAG_KEYS},
            "attributes": {},
            "kie_linking": [],
        }
        apply_candidate_flags(
            shape,
            visibility=p["visibility"],
            occluded_by_flags=occluded_by_flags_from_value(occluded_by),
            group_id=own_gid,
        )
        shapes.append(shape)
    payload = {
        "version": NATIVE_VERSION,
        "flags": {key: False for key in IMAGE_FLAG_KEYS},
        "checked": False,
        "shapes": shapes,
        "imagePath": image_filename,
        "imageData": None,
        "imageHeight": int(height),
        "imageWidth": int(width),
        "description": "",
    }
    payload["flags"][f"occlusion_{predictions['image_occlusion_level']}"] = True
    return payload


# ---------------------------------------------------------------------------
# 验证样本独立预测（不读取验证样本人工属性）
# ---------------------------------------------------------------------------
def run_validation_predictions(
    output_dir: Path,
    *,
    trial_manifest_path: Path = TRIAL_DIR / "preannotation_manifest.json",
    batch_dir: Path = BATCH_DIR,
    study_root: Path = OCCLUSION_STUDY_DIR,
) -> dict[str, Any]:
    config = load_tracking_config(DEFAULT_CONFIG_PATH)
    verify_official_model(config, DEFAULT_CONFIG_PATH)
    _ensure_new_dir(output_dir)
    trial_manifest = json.loads(trial_manifest_path.read_text(encoding="utf-8"))
    trial_index = {item["copied_image_filename"]: item for item in trial_manifest["images"]}
    meta_by_key: dict[str, dict[str, Any]] = {}
    selected_by_key: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for key, fi, filename in VALIDATION_SPECS:
        selected_by_key[key].append((fi, filename))
        if key not in meta_by_key:
            meta_path = study_root / "metadata" / f"{key}.json"
            meta_by_key[key] = json.loads(meta_path.read_text(encoding="utf-8"))

    trackings: dict[str, VideoTracking] = {}
    for key in ["Multiple_cats", "partially_blocked", "eating"]:
        video_path = Path(meta_by_key[key]["video_path"])
        trackings[key] = track_full_video(key, video_path, config)
    anchors = build_anchor_map(batch_dir, trackings, excluded_frames=VALIDATION_FRAMES)

    output_dir.mkdir(parents=True, exist_ok=False)
    images_dir = output_dir / "images"
    images_dir.mkdir()
    frame_evidence: list[dict[str, Any]] = []
    try:
        for key, fi, filename in VALIDATION_SPECS:
            meta = meta_by_key[key]
            frame_meta = next(item for item in meta["frames"] if item["frame_index"] == fi)
            item = trial_index.get(filename)
            if item is None:
                raise SmartPreannotationError(f"验证样本原始 AI 预测 manifest 缺少 {filename}")
            source_dir = Path(meta["extraction"]["output_dir"])
            source_png = source_dir / filename
            if not source_png.is_file():
                raise SmartPreannotationError(f"验证样本源图片不存在: {source_png}")
            if _sha256_file(source_png) != frame_meta["sha256"]:
                raise SmartPreannotationError(f"验证样本源图片 SHA256 不一致: {source_png}")
            dst_png = images_dir / filename
            shutil.copy2(source_png, dst_png)
            if _sha256_file(dst_png) != frame_meta["sha256"]:
                raise SmartPreannotationError(f"验证样本复制后 SHA256 不一致: {dst_png}")
            image = cv2.imread(str(dst_png), cv2.IMREAD_COLOR)
            if image is None:
                raise SmartPreannotationError(f"无法打开验证样本图片: {dst_png}")
            height, width = image.shape[:2]
            if (width, height) != (meta["width"], meta["height"]):
                raise SmartPreannotationError(f"验证样本分辨率不一致: {dst_png}")
            boxes = [
                {"bbox": [float(v) for v in det["bbox_xyxy"]], "score": det["score"]} for det in item["detections"]
            ]
            predictions = predict_frame_attributes(
                fi,
                width,
                height,
                boxes,
                trackings[key],
                anchors[key]["track_to_group_id"],
                image_bgr=image,
            )
            payload = build_native_from_predictions(filename, width, height, predictions)
            native_path = images_dir / f"{Path(filename).stem}.json"
            _write_json_exclusive(native_path, payload)
            frame_evidence.append(
                {
                    "video_key": key,
                    "frame_index": fi,
                    "timestamp_ms": frame_meta["timestamp_ms"],
                    "filename": filename,
                    "width": width,
                    "height": height,
                    "source_png": str(source_png),
                    "source_png_sha256": frame_meta["sha256"],
                    "native_json": native_path.name,
                    "native_json_sha256": _sha256_file(native_path),
                    "input_boxes_origin": "original AI detections from preannotation_trial/preannotation_manifest.json (NOT human-corrected boxes)",
                    "validation_human_answers_read": False,
                    "predictions": predictions,
                    "attribute_sources": {
                        "note": "全部属性均为 AI 候选（validation 预测未读取人工属性）",
                        "default": "ai_candidate",
                    },
                }
            )
        manifest = {
            "schema_version": "1.0",
            "stage": "B1.5",
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "mode": "validation",
            "tool": "scripts/smart_attribute_preannotate.py",
            "not_ground_truth": True,
            "model": {
                "weights_path": str(config.model_path),
                "weights_sha256": _sha256_file(Path(config.model_path)),
                "tracking_config_path": str(DEFAULT_CONFIG_PATH),
                "tracking_config_sha256": _sha256_file(DEFAULT_CONFIG_PATH),
                "conf": config.conf,
                "iou": config.iou,
                "imgsz": config.imgsz,
                "classes": list(config.classes),
                "tracker": config.tracker,
                "note": "ByteTrackTracker(max_det=20, min_box_px=24.0) 全视频连续跟踪；仅作候选，不是真值",
            },
            "validation_samples": [
                {"video_key": k, "frame_index": fi, "filename": fn} for k, fi, fn in VALIDATION_SPECS
            ],
            "anchors_excluded_validation_frames": {k: sorted(v) for k, v in VALIDATION_FRAMES.items()},
            "anchors": anchors,
            "tracking": {
                key: {
                    "video_path": str(t.video_path),
                    "frame_count": t.frame_count,
                    "elapsed_seconds": round(t.elapsed_seconds, 3),
                    "track_ids": list(t.track_ids),
                }
                for key, t in trackings.items()
            },
            "frames": frame_evidence,
        }
        _write_json_exclusive(output_dir / "smart_manifest.json", manifest)
        return manifest
    except Exception:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise


# ---------------------------------------------------------------------------
# 部分人工标注保护合并（独立目录）
# ---------------------------------------------------------------------------
def _human_snapshot(data: dict[str, Any]) -> dict[str, Any]:
    """提取必须保护的人工字段/bbox（用于前后对比验证）。"""
    frames_shapes = []
    for shape in data.get("shapes", []):
        st = _shape_flag_state(shape)
        frames_shapes.append(
            {
                "points": copy.deepcopy(shape.get("points")),
                "score": shape.get("score"),
                "group_id": shape.get("group_id") if st["group_id_filled"] else None,
                "visibility_active": st["visibility_active"] if st["visibility_filled"] else None,
                "occluded_by_active": st["occluded_by_active"] if st["occluded_by_filled"] else None,
                "description": shape.get("description"),
                "difficult": shape.get("difficult"),
                "attributes": copy.deepcopy(shape.get("attributes")),
                "shape_type": shape.get("shape_type"),
                "label": shape.get("label"),
                "review_status": shape.get("review_status"),
            }
        )
    top_flags = data.get("flags") or {}
    image_active = [k for k in IMAGE_FLAG_KEYS if top_flags.get(k) is True]
    return {
        "shapes": frames_shapes,
        "image_active": image_active if len(image_active) == 1 else None,
        "checked": data.get("checked"),
        "description": data.get("description"),
        "version": data.get("version"),
        "imagePath": data.get("imagePath"),
        "imageWidth": data.get("imageWidth"),
        "imageHeight": data.get("imageHeight"),
    }


def merge_partial_frame(
    data: dict[str, Any],
    predictions: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """对部分人工标注帧：保护全部人工字段/bbox，仅补尚未填写的属性；返回 (合并结果, 来源记录)。"""
    merged = copy.deepcopy(data)
    shapes = merged.get("shapes", [])
    pred_boxes = predictions.get("boxes", [])
    if len(shapes) != len(pred_boxes):
        raise SmartPreannotationError("合并时 predictions 与 shape 数量不一致")
    before_snapshot = _human_snapshot(data)
    sources: dict[str, Any] = {
        "frame": {},
        "shapes": [],
    }
    frame_flags = merged.get("flags") or {}
    frame_active = [k for k in IMAGE_FLAG_KEYS if frame_flags.get(k) is True]
    image_filled = len(frame_active) == 1
    ai_added = False

    # 第一遍：确定最终 group_id（人工优先，AI 仅在未填时补充且不得与同帧已有重复）
    used_gids: set[int] = set()
    final_gids: list[int | None] = [None] * len(shapes)
    gid_sources: list[str] = ["unfilled"] * len(shapes)
    for idx, shape in enumerate(shapes):
        gid = shape.get("group_id")
        if isinstance(gid, int) and not isinstance(gid, bool):
            if gid in used_gids:
                raise SmartPreannotationError(f"人工标注存在同帧重复 group_id={gid}，拒绝合并")
            used_gids.add(gid)
            final_gids[idx] = gid
            gid_sources[idx] = "human"
    for idx, shape in enumerate(shapes):
        if final_gids[idx] is not None:
            continue
        candidate = pred_boxes[idx].get("group_id_candidate")
        if isinstance(candidate, int) and not isinstance(candidate, bool) and candidate not in used_gids:
            final_gids[idx] = candidate
            used_gids.add(candidate)
            gid_sources[idx] = "ai_candidate"
            ai_added = True
        else:
            gid_sources[idx] = "ai_candidate"  # 候选无法可靠关联 -> unknown（native null）
            ai_added = True

    # 第二遍：写入缺失属性
    shape_source_records: list[dict[str, Any]] = []
    for idx, shape in enumerate(shapes):
        orig_state = _shape_flag_state(data["shapes"][idx])
        pred = pred_boxes[idx]
        src = {"index": idx, "sources": {}, "candidates": {}}
        # group_id
        if orig_state["group_id_filled"]:
            src["sources"]["group_id"] = "human"
        else:
            shape["group_id"] = final_gids[idx]
            src["sources"]["group_id"] = "ai_candidate"
            src["candidates"]["group_id"] = "unknown" if final_gids[idx] is None else f"cat_{final_gids[idx]:02d}"
        # visibility
        if orig_state["visibility_filled"]:
            src["sources"]["visibility"] = "human"
        else:
            vis = pred.get("visibility")
            if vis not in {"visible", "partial", "heavy", "unknown"}:
                vis = "unknown"
            flags = dict(shape.get("flags") or {key: False for key in LABEL_FLAG_KEYS})
            for key in VISIBILITY_FLAG_KEYS:
                flags[key] = False
            flags[f"visibility_{vis}"] = True
            shape["flags"] = flags
            src["sources"]["visibility"] = "ai_candidate"
            src["candidates"]["visibility"] = vis
            if orig_state["visibility_active"] != [f"visibility_{vis}"]:
                ai_added = True
        # occluded_by
        if orig_state["occluded_by_filled"]:
            src["sources"]["occluded_by"] = "human"
        else:
            occluder_indices = [i for i in pred.get("occluder_indices", []) if i != idx]
            if pred.get("occluded_by") == "unknown" or pred.get("visibility") == "unknown":
                occ_value: str | list[str] | None = "unknown"
            else:
                occ_value = _resolve_occluded_by(occluder_indices, final_gids, final_gids[idx])
                if pred.get("occluded_by") is None:
                    occ_value = None
                elif occ_value is None:
                    occ_value = "unknown"
            flags = dict(shape.get("flags") or {key: False for key in LABEL_FLAG_KEYS})
            for key in OCCLUDED_BY_FLAG_KEYS:
                flags[key] = False
            for key in occluded_by_flags_from_value(occ_value):
                flags[key] = True
            shape["flags"] = flags
            src["sources"]["occluded_by"] = "ai_candidate"
            src["candidates"]["occluded_by"] = occ_value
            ai_added = True
        # 补齐缺失的 flag 键（保持 15 键结构）
        flags = shape.get("flags") or {}
        for key in LABEL_FLAG_KEYS:
            flags.setdefault(key, False)
        shape["flags"] = flags
        shape_source_records.append(src)

    # 帧级 Image Flags
    flags = dict(merged.get("flags") or {key: False for key in IMAGE_FLAG_KEYS})
    if image_filled:
        sources["frame"]["occlusion_level"] = "human"
    else:
        cand_flag = predictions.get("image_occlusion_level", "unknown")
        if cand_flag not in {"none", "low", "medium", "high", "unknown"}:
            cand_flag = "unknown"
        for key in IMAGE_FLAG_KEYS:
            flags[key] = False
        flags[f"occlusion_{cand_flag}"] = True
        sources["frame"]["occlusion_level"] = "ai_candidate"
        sources["frame"]["occlusion_level_candidate"] = cand_flag
        ai_added = True
    for key in IMAGE_FLAG_KEYS:
        flags.setdefault(key, False)
    merged["flags"] = flags
    sources["shapes"] = shape_source_records

    # 有 AI 新增属性的图片保持未复核；完整人工复核帧不进入本函数（原样复制）
    original_checked = merged.get("checked")
    if ai_added:
        merged["checked"] = False
    sources["frame"]["original_checked"] = original_checked
    sources["frame"]["new_checked"] = merged.get("checked")
    sources["ai_added"] = ai_added
    sources["human_protected_before"] = before_snapshot
    after_snapshot = _human_snapshot(merged)
    # 人工字段保护核对：原始人工值必须与合并后对应值逐项相等
    protected_ok = True
    for idx, (b, a) in enumerate(zip(before_snapshot["shapes"], after_snapshot["shapes"])):
        for key in ("points", "score", "description", "difficult", "attributes", "shape_type", "label"):
            if b[key] != a[key]:
                protected_ok = False
        if b["group_id"] is not None and a["group_id"] != b["group_id"]:
            protected_ok = False
        if b["visibility_active"] is not None and a["visibility_active"] != b["visibility_active"]:
            protected_ok = False
        if b["occluded_by_active"] is not None and a["occluded_by_active"] != b["occluded_by_active"]:
            protected_ok = False
    if (
        before_snapshot["image_active"] is not None
        and after_snapshot["image_active"] != before_snapshot["image_active"]
    ):
        protected_ok = False
    if before_snapshot["description"] != after_snapshot["description"]:
        protected_ok = False
    if not protected_ok:
        raise SmartPreannotationError("合并后人工字段保护核对失败")
    sources["human_fields_preserved"] = True
    return merged, sources


def run_protected_merge(
    output_dir: Path,
    *,
    batch_dir: Path = BATCH_DIR,
    study_root: Path = OCCLUSION_STUDY_DIR,
    backup_dir: Path = BACKUP_DIR,
) -> dict[str, Any]:
    """生成独立智能属性目录：已复核/未标注帧原样复制；部分人工帧仅补充缺失属性。"""
    config = load_tracking_config(DEFAULT_CONFIG_PATH)
    verify_official_model(config, DEFAULT_CONFIG_PATH)
    _ensure_new_dir(output_dir)
    meta_by_key: dict[str, dict[str, Any]] = {}
    for key in ["Multiple_cats", "partially_blocked", "eating"]:
        meta_path = study_root / "metadata" / f"{key}.json"
        meta_by_key[key] = json.loads(meta_path.read_text(encoding="utf-8"))

    trackings: dict[str, VideoTracking] = {}
    for key in ["Multiple_cats", "partially_blocked", "eating"]:
        video_path = Path(meta_by_key[key]["video_path"])
        trackings[key] = track_full_video(key, video_path, config)
    anchors = build_anchor_map(batch_dir, trackings, excluded_frames=VALIDATION_FRAMES)

    output_dir.mkdir(parents=True, exist_ok=False)
    video_records: dict[str, Any] = {}
    total_counts: dict[str, int] = defaultdict(int)
    total_ai_added_frames = 0
    try:
        for key in ["Multiple_cats", "partially_blocked", "eating"]:
            src_images = batch_dir / key / "images"
            dst_dir = output_dir / key / "images"
            dst_dir.mkdir(parents=True)
            meta_frames = {item["filename"]: item for item in meta_by_key[key]["frames"]}
            frames_records: list[dict[str, Any]] = []
            counts: dict[str, int] = defaultdict(int)
            for filename, frame_meta in sorted(meta_frames.items(), key=lambda kv: kv[1]["frame_index"]):
                src_png = src_images / filename
                src_json = src_images / f"{Path(filename).stem}.json"
                if not src_png.is_file() or not src_json.is_file():
                    raise SmartPreannotationError(f"缺少源文件: {src_png} / {src_json}")
                if _sha256_file(src_png) != frame_meta["sha256"]:
                    raise SmartPreannotationError(f"源图 SHA256 与元数据不一致: {src_png}")
                dst_png = dst_dir / filename
                dst_json = dst_dir / f"{Path(filename).stem}.json"
                data = json.loads(src_json.read_text(encoding="utf-8"))
                classification = classify_frame_state(data)
                state = classification["state"]
                counts[state] += 1
                total_counts[state] += 1
                shutil.copy2(src_png, dst_png)
                if _sha256_file(dst_png) != frame_meta["sha256"]:
                    raise SmartPreannotationError(f"复制后图片 SHA256 不一致: {dst_png}")
                record: dict[str, Any] = {
                    "video_key": key,
                    "frame_index": frame_meta["frame_index"],
                    "filename": filename,
                    "state": state,
                    "source_json": str(src_json),
                    "source_json_sha256": _sha256_file(src_json),
                    "output_json": str(dst_json),
                    "png_sha256": frame_meta["sha256"],
                }
                if state in {"reviewed", "human_complete", "unannotated"}:
                    shutil.copy2(src_json, dst_json)
                    record["output_json_sha256"] = _sha256_file(dst_json)
                    record["output_unchanged_copy"] = True
                    source_kind = "human" if state in {"reviewed", "human_complete"} else "unfilled"
                    record["attribute_sources"] = {
                        "frame": {"occlusion_level": source_kind},
                        "shapes": [
                            {
                                "index": idx,
                                "sources": {
                                    "group_id": source_kind,
                                    "visibility": source_kind,
                                    "occluded_by": source_kind,
                                },
                            }
                            for idx in range(len(data.get("shapes", [])))
                        ],
                    }
                    if state == "unannotated":
                        counts["unannotated_copied"] += 1
                elif state == "partial_human":
                    image = cv2.imread(str(src_png), cv2.IMREAD_COLOR)
                    if image is None:
                        raise SmartPreannotationError(f"无法读取部分标注图片: {src_png}")
                    height, width = image.shape[:2]
                    boxes = [
                        {"bbox": bbox_of_shape(shape), "score": shape.get("score")} for shape in data.get("shapes", [])
                    ]
                    predictions = predict_frame_attributes(
                        frame_meta["frame_index"],
                        width,
                        height,
                        boxes,
                        trackings[key],
                        anchors[key]["track_to_group_id"],
                        image_bgr=image,
                    )
                    merged, sources = merge_partial_frame(data, predictions)
                    _write_json_exclusive(dst_json, merged)
                    record["output_json_sha256"] = _sha256_file(dst_json)
                    record["output_unchanged_copy"] = False
                    record["attribute_sources"] = sources
                    record["predictions_evidence"] = predictions
                    if sources["ai_added"]:
                        counts["partial_ai_added"] += 1
                        total_ai_added_frames += 1
                    frames_records.append(record)
                else:
                    raise SmartPreannotationError(f"未知状态: {state}")
                if state != "partial_human":
                    frames_records.append(record)
            video_records[key] = {
                "images_dir": str(dst_dir),
                "frame_counts": dict(counts),
                "total_frames": len(frames_records),
                "frames": frames_records,
            }
        merge_manifest = {
            "schema_version": "1.0",
            "stage": "B1.5",
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "mode": "protect-merge",
            "tool": "scripts/smart_attribute_preannotate.py",
            "not_ground_truth": True,
            "policy": {
                "reviewed_or_complete_human": "原样复制（PNG+JSON 字节一致）",
                "partial_human": "保留全部人工字段与人工 bbox；仅对未填写属性补充 AI 候选；因有 AI 新增属性 checked=false",
                "unannotated": "原样复制，属性保持尚未填写（未强行批量填充）",
                "validation_anchor_separation": "5 张验证样本帧不作为身份锚点",
            },
            "backup_reference": {
                "backup_dir": str(backup_dir),
                "backup_manifest": str(backup_dir / "backup_manifest.json"),
                "backup_manifest_sha256": _sha256_file(backup_dir / "backup_manifest.json")
                if (backup_dir / "backup_manifest.json").is_file()
                else None,
            },
            "model": {
                "weights_path": str(config.model_path),
                "weights_sha256": _sha256_file(Path(config.model_path)),
                "tracking_config_sha256": _sha256_file(DEFAULT_CONFIG_PATH),
                "conf": config.conf,
                "iou": config.iou,
                "imgsz": config.imgsz,
                "classes": list(config.classes),
            },
            "anchors": anchors,
            "tracking": {
                key: {
                    "frame_count": t.frame_count,
                    "elapsed_seconds": round(t.elapsed_seconds, 3),
                    "track_ids": list(t.track_ids),
                }
                for key, t in trackings.items()
            },
            "state_counts": dict(total_counts),
            "partial_frames_with_ai_added": total_ai_added_frames,
            "videos": video_records,
        }
        _write_json_exclusive(output_dir / "merge_manifest.json", merge_manifest)
        return merge_manifest
    except Exception:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage B1.5 智能属性候选预标注（验证/受保护合并）")
    parser.add_argument("--mode", choices=["validation", "protect-merge"], required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--source-batch", default=str(BATCH_DIR))
    parser.add_argument("--trial-manifest", default=str(TRIAL_DIR / "preannotation_manifest.json"))
    parser.add_argument("--backup-dir", default=str(BACKUP_DIR))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    output_dir = Path(args.output_dir)
    try:
        t0 = time.perf_counter()
        if args.mode == "validation":
            manifest = run_validation_predictions(
                output_dir,
                trial_manifest_path=Path(args.trial_manifest),
                batch_dir=Path(args.source_batch),
            )
            summary = {
                "mode": "validation",
                "output_dir": str(output_dir),
                "images_dir": str(output_dir / "images"),
                "manifest": str(output_dir / "smart_manifest.json"),
                "samples": len(manifest["frames"]),
                "elapsed_seconds": round(time.perf_counter() - t0, 3),
                "anchor_frames": {k: len(v["anchor_frames"]) for k, v in manifest["anchors"].items()},
                "not_ground_truth": True,
            }
        else:
            manifest = run_protected_merge(
                output_dir,
                batch_dir=Path(args.source_batch),
                backup_dir=Path(args.backup_dir),
            )
            summary = {
                "mode": "protect-merge",
                "output_dir": str(output_dir),
                "manifest": str(output_dir / "merge_manifest.json"),
                "state_counts": manifest["state_counts"],
                "partial_frames_with_ai_added": manifest["partial_frames_with_ai_added"],
                "video_dirs": {k: v["images_dir"] for k, v in manifest["videos"].items()},
                "elapsed_seconds": round(time.perf_counter() - t0, 3),
                "not_ground_truth": True,
            }
    except (SmartPreannotationError, OSError, ValueError, RuntimeError, StopIteration) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
