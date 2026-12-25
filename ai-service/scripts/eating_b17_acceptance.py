"""Stage B1.7：Eating 最新人工标注扫描、备份、合并与完整性审计。

约束：
- 只读两个来源目录（preannotation_batch/eating 的 26 张已复核帧；
  propagation_eating_b16 的 22 张最新人工标注），不覆盖任何源目录；
- 备份最新人工标注 JSON 及 SHA256 到独立目录；
- 在独立目录合并 48 PNG + 48 JSON（一一对应、无重复、无遗漏）；
- 原生字段完整性审计：不把未填写属性自动视为人工确认，不自动标记复核通过；
- 运行现有转换器/校验器做诊断（临时副本仅在内存/临时目录收边越界坐标，不改源）；
- 对比 B1.6 原始候选记录与最新人工标注，统计辅助效果；
- 不修改权重/配置/模板/历史结果，不安装依赖，不启动 B2。
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import re
import shutil
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from scripts.convert_xanylabeling_annotations import (  # noqa: E402
    ConversionError,
    _convert_native_frame,
    convert_native_annotations,
)
from scripts.preannotate_occlusion_frames import (  # noqa: E402
    IMAGE_FLAG_KEYS,
    LABEL_FLAG_KEYS,
    OCCLUSION_STUDY_DIR,
)
from scripts.smart_attribute_preannotate import bbox_of_shape, classify_frame_state  # noqa: E402
from scripts.validate_occlusion_annotations import validate_annotations  # noqa: E402

SOURCE_EATING_DIR = AI_SERVICE_ROOT / "outputs" / "preannotation_batch" / "eating" / "images"
B16_EATING_DIR = AI_SERVICE_ROOT / "outputs" / "propagation_eating_b16" / "images"
B16_MANIFEST_PATH = AI_SERVICE_ROOT / "outputs" / "propagation_eating_b16" / "propagation_manifest.json"
B16_BACKUP_MANIFEST_PATH = AI_SERVICE_ROOT / "outputs" / "preannotation_batch_backup_b16" / "backup_manifest.json"
METADATA_PATH = OCCLUSION_STUDY_DIR / "metadata" / "eating.json"
DEFAULT_BACKUP_DIR = AI_SERVICE_ROOT / "outputs" / "eating_reviewed_b17_backup"
DEFAULT_OUTPUT_DIR = AI_SERVICE_ROOT / "outputs" / "eating_reviewed_b17"

EXPECTED_TOTAL_FRAMES = 48
CAT_TOKEN_RE = re.compile(r"^cat_(\d+)$")


class AcceptanceError(ValueError):
    """输入/保护/输出条件不满足。"""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json_exclusive(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def _frame_index_from_stem(stem: str) -> int:
    parts = stem.rsplit("_", 1)
    if len(parts) != 2 or not parts[1].isdigit():
        raise AcceptanceError(f"无法从文件名解析帧号: {stem}")
    return int(parts[1])


def _frame_filename(frame_index: int) -> str:
    return f"Multiple_cats_are_eating_frame_{frame_index:06d}"


def _ensure_new_dir(path: Path) -> None:
    if path.exists():
        raise AcceptanceError(f"输出目录已存在，拒绝覆盖: {path}")
    resolved = path.resolve()
    forbidden = [
        SOURCE_EATING_DIR.resolve(),
        B16_EATING_DIR.resolve(),
        OCCLUSION_STUDY_DIR.resolve(),
        (AI_SERVICE_ROOT / "outputs" / "smart_preannotation_batch").resolve(),
        (AI_SERVICE_ROOT / "outputs" / "smart_preannotation_trial").resolve(),
        (AI_SERVICE_ROOT / "outputs" / "preannotation_batch_backup_b15").resolve(),
        (AI_SERVICE_ROOT / "outputs" / "preannotation_batch_backup_b16").resolve(),
    ]
    for protected in forbidden:
        if resolved == protected or protected in resolved.parents:
            raise AcceptanceError(f"输出目录不能位于受保护目录: {path}")


def _active_keys(flags: dict[str, Any] | None, prefix: str) -> list[str]:
    return [key for key in LABEL_FLAG_KEYS if key.startswith(prefix) and (flags or {}).get(key) is True]


def _visibility_value(flags: dict[str, Any] | None) -> tuple[list[str], str | None]:
    active = [key.replace("visibility_", "") for key in _active_keys(flags, "visibility_")]
    return active, active[0] if len(active) == 1 else None


def _occluded_by_tokens(flags: dict[str, Any] | None) -> list[str]:
    return sorted(key.replace("occluded_by_", "") for key in _active_keys(flags, "occluded_by_"))


def _occluded_by_value(tokens: list[str]) -> Any:
    if not tokens:
        return "MISSING"
    if tokens == ["none"]:
        return None
    if len(tokens) == 1:
        return tokens[0]
    return sorted(tokens)


def _normalize_occ_value(value: Any) -> Any:
    if value is None:
        return "none"
    if isinstance(value, list):
        return sorted(value)
    return value


def _apply_occ_normalized(value: Any) -> Any:
    if value is None:
        return "none"
    if value == "unknown":
        return "unknown"
    if isinstance(value, list):
        return sorted(value)
    return value


def audit_native_frame(
    frame_index: int,
    data: dict[str, Any],
    *,
    width: int = 2560,
    height: int = 1440,
) -> dict[str, Any]:
    """对单个原生 JSON 做严格字段完整性/合法性审计（不修改数据）。"""
    shapes = data.get("shapes") or []
    issues: list[dict[str, Any]] = []
    missing_fields: list[dict[str, Any]] = []
    bbox_oob: list[dict[str, Any]] = []

    def add_issue(
        kind: str, detail: str, *, severity: str = "error", shape_index: int | None = None, group_id: Any = None
    ) -> None:
        issues.append(
            {
                "kind": kind,
                "severity": severity,
                "shape_index": shape_index,
                "group_id": group_id,
                "detail": detail,
            }
        )

    top_flags = data.get("flags")
    image_active: list[str] = []
    if not isinstance(top_flags, dict):
        add_issue("invalid_image_flags", "顶层 flags 不是对象")
    else:
        if set(top_flags.keys()) != set(IMAGE_FLAG_KEYS):
            add_issue("invalid_image_flag_keys", f"顶层 flags 键集合异常: {sorted(top_flags.keys())}")
        if not all(isinstance(top_flags.get(key), bool) for key in IMAGE_FLAG_KEYS):
            add_issue("invalid_image_flag_type", "顶层 flags 存在非布尔值")
        active_full = [key for key in IMAGE_FLAG_KEYS if top_flags.get(key) is True]
        image_active = [key.replace("occlusion_", "") for key in active_full]
        if len(image_active) != 1:
            add_issue("invalid_image_flag_count", f"顶层 Image Flags 激活数量={len(image_active)}: {image_active}")

    gid_values: list[int] = []
    for shape in shapes:
        gid = shape.get("group_id")
        if isinstance(gid, int) and not isinstance(gid, bool) and gid >= 0:
            gid_values.append(gid)
        elif gid is not None:
            add_issue("invalid_group_id", f"非法 group_id={gid!r}", group_id=gid)
    present_tokens = {f"cat_{value:02d}" for value in gid_values}

    gid_counter = Counter(gid_values)
    for gid, count in sorted(gid_counter.items()):
        if count > 1:
            indices = [
                index
                for index, shape in enumerate(shapes)
                if shape.get("group_id") == gid
                and isinstance(shape.get("group_id"), int)
                and not isinstance(shape.get("group_id"), bool)
            ]
            add_issue("duplicate_group_id", f"同帧重复 group_id=cat_{gid:02d} 出现在 shapes{indices}", group_id=gid)

    shape_audits: list[dict[str, Any]] = []
    for index, shape in enumerate(shapes):
        gid = shape.get("group_id")
        gid_filled = isinstance(gid, int) and not isinstance(gid, bool) and gid >= 0
        flags = shape.get("flags")
        shape_issues: list[str] = []
        flag_keys_valid = (
            isinstance(flags, dict)
            and set(flags.keys()) == set(LABEL_FLAG_KEYS)
            and all(isinstance(flags.get(key), bool) for key in LABEL_FLAG_KEYS)
        )
        if not isinstance(flags, dict):
            add_issue("invalid_shape_flags", "shape flags 不是对象", shape_index=index, group_id=gid)
            shape_issues.append("invalid_shape_flags")
        elif set(flags.keys()) != set(LABEL_FLAG_KEYS):
            add_issue(
                "invalid_shape_flag_keys",
                f"shape flags 键集合异常: 缺失={sorted(set(LABEL_FLAG_KEYS) - set(flags.keys()))} 多余={sorted(set(flags.keys()) - set(LABEL_FLAG_KEYS))}",
                shape_index=index,
                group_id=gid,
            )
            shape_issues.append("invalid_shape_flag_keys")
        elif any(not isinstance(flags.get(key), bool) for key in LABEL_FLAG_KEYS):
            add_issue("invalid_shape_flag_type", "shape flags 存在非布尔值", shape_index=index, group_id=gid)
            shape_issues.append("invalid_shape_flag_type")

        if shape.get("label") != "cat" or shape.get("shape_type") != "rectangle":
            add_issue(
                "invalid_shape_type",
                f"仅支持 label='cat'、shape_type='rectangle'，实际 label={shape.get('label')!r}, shape_type={shape.get('shape_type')!r}",
                shape_index=index,
                group_id=gid,
            )
        points = shape.get("points")
        if (
            not isinstance(points, list)
            or len(points) != 4
            or any(
                not isinstance(pt, (list, tuple))
                or len(pt) != 2
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in pt)
                for pt in points
            )
        ):
            add_issue("invalid_points", f"rectangle points 非法: {points!r}", shape_index=index, group_id=gid)
            bbox = bbox_of_shape(shape)
        else:
            bbox = bbox_of_shape(shape)

        x1, y1, x2, y2 = bbox
        oob_points: list[dict[str, Any]] = []
        for point_index, point in enumerate(points if isinstance(points, list) else []):
            if point[0] < 0 or point[0] > width or point[1] < 0 or point[1] > height:
                oob_points.append({"point_index": point_index, "x": point[0], "y": point[1]})
        in_bounds = x1 >= 0 and y1 >= 0 and x2 <= width and y2 <= height
        if not in_bounds:
            add_issue(
                "bbox_out_of_bounds",
                f"bbox 超出 {width}x{height}: [{x1}, {y1}, {x2}, {y2}]",
                shape_index=index,
                group_id=gid,
            )
            shape_issues.append("bbox_out_of_bounds")
            bbox_oob.append(
                {
                    "frame_index": frame_index,
                    "shape_index": index,
                    "group_id": gid,
                    "bbox": [x1, y1, x2, y2],
                    "excess_right": round(max(0.0, x2 - width), 10),
                    "excess_bottom": round(max(0.0, y2 - height), 10),
                    "out_of_bounds_points": oob_points,
                }
            )

        vis_active, vis_value = _visibility_value(flags if isinstance(flags, dict) else None)
        occ_tokens = _occluded_by_tokens(flags if isinstance(flags, dict) else None)
        if not gid_filled:
            if gid is None:
                add_issue(
                    "missing_group_id",
                    "group_id 未填写（null）",
                    severity="incomplete",
                    shape_index=index,
                    group_id=None,
                )
                missing_fields.append(
                    {"frame_index": frame_index, "shape_index": index, "group_id": None, "field": "group_id"}
                )
            shape_issues.append("missing_group_id")
        if len(vis_active) == 0:
            add_issue(
                "missing_visibility", "visibility flag 未填写", severity="incomplete", shape_index=index, group_id=gid
            )
            missing_fields.append(
                {"frame_index": frame_index, "shape_index": index, "group_id": gid, "field": "visibility"}
            )
            shape_issues.append("missing_visibility")
        elif len(vis_active) > 1:
            add_issue(
                "invalid_visibility_multiple", f"visibility 多个激活: {vis_active}", shape_index=index, group_id=gid
            )
        if len(occ_tokens) == 0:
            add_issue(
                "missing_occluded_by", "occluded_by flag 未填写", severity="incomplete", shape_index=index, group_id=gid
            )
            missing_fields.append(
                {"frame_index": frame_index, "shape_index": index, "group_id": gid, "field": "occluded_by"}
            )
            shape_issues.append("missing_occluded_by")

        own_token = f"cat_{gid:02d}" if gid_filled else None
        multi_source = len(occ_tokens) >= 2
        if multi_source:
            if "none" in occ_tokens:
                add_issue(
                    "illegal_multi_occluded_by",
                    f"occluded_by_none 不能与其他来源混选: {occ_tokens}",
                    shape_index=index,
                    group_id=gid,
                )
                shape_issues.append("illegal_multi_occluded_by")
            if "unknown" in occ_tokens:
                add_issue(
                    "illegal_multi_occluded_by",
                    f"occluded_by_unknown 不能与其他来源混选: {occ_tokens}",
                    shape_index=index,
                    group_id=gid,
                )
                shape_issues.append("illegal_multi_occluded_by")
            for token in occ_tokens:
                if token not in {"other"} and not CAT_TOKEN_RE.fullmatch(token):
                    add_issue(
                        "illegal_multi_occluded_by",
                        f"多来源列表包含非法来源 {token!r}: {occ_tokens}",
                        shape_index=index,
                        group_id=gid,
                    )
                    shape_issues.append("illegal_multi_occluded_by")
        for token in occ_tokens:
            if token in {"none", "unknown", "other"}:
                continue
            match = CAT_TOKEN_RE.fullmatch(token)
            if not match:
                add_issue("invalid_occluded_by_token", f"非法遮挡来源 {token!r}", shape_index=index, group_id=gid)
                shape_issues.append("invalid_occluded_by_token")
                continue
            if own_token is not None and token == own_token:
                add_issue("self_occluded_by", f"occluded_by 指向自身 {token}", shape_index=index, group_id=gid)
                shape_issues.append("self_occluded_by")
            if token not in present_tokens:
                add_issue(
                    "dangling_occluded_by",
                    f"occluded_by 引用 {token} 不在本帧身份集合 {sorted(present_tokens)}",
                    shape_index=index,
                    group_id=gid,
                )
                shape_issues.append("dangling_occluded_by")

        shape_audits.append(
            {
                "index": index,
                "group_id": gid if gid_filled else None,
                "group_id_raw": gid,
                "group_id_filled": gid_filled,
                "visibility_active": vis_active,
                "visibility": vis_value,
                "visibility_filled": len(vis_active) == 1,
                "occluded_by_tokens": occ_tokens,
                "occluded_by_value": _occluded_by_value(occ_tokens),
                "occluded_by_filled": len(occ_tokens) >= 1,
                "occluded_by_multi_source": multi_source,
                "bbox": bbox,
                "bbox_in_bounds": in_bounds,
                "review_status": shape.get("review_status"),
                "label": shape.get("label"),
                "shape_type": shape.get("shape_type"),
                "flag_keys_valid": flag_keys_valid,
                "issues": shape_issues,
            }
        )

    state_info = classify_frame_state(data)
    state = state_info["state"]
    complete = (
        len(shape_audits) > 0
        and len(image_active) == 1
        and all(
            item["group_id_filled"] and item["visibility_filled"] and item["occluded_by_filled"]
            for item in shape_audits
        )
        and all(item["flag_keys_valid"] for item in shape_audits)
    )
    checked = data.get("checked")
    reviewed = complete and checked is True and state == "reviewed"
    if checked is not True:
        add_issue("not_checked", f"checked={checked!r}，未复核", severity="incomplete")
    if complete and checked is True and state != "reviewed":
        add_issue("state_mismatch", f"字段完整且 checked=true 但状态={state!r}")
    return {
        "frame_index": frame_index,
        "state": state,
        "checked": checked,
        "complete": complete,
        "reviewed": reviewed,
        "checked_true_but_incomplete": checked is True and not complete,
        "image_flag_active": image_active,
        "shape_count": len(shapes),
        "shapes": shape_audits,
        "issues": issues,
        "missing_fields": missing_fields,
        "bbox_oob": bbox_oob,
    }


def _frame_center(shape_audit: dict[str, Any]) -> tuple[float, float]:
    x1, y1, x2, y2 = shape_audit["bbox"]
    return (x1 + x2) / 2.0, (y1 + y2) / 2.0


def compute_cross_frame_hints(
    frame_audits: Sequence[dict[str, Any]], *, threshold_px: float = 100.0, max_dt: int = 2
) -> dict[str, Any]:
    """跨帧身份提示（启发式，仅提示复核，不判错、不改数据）。"""
    ordered = sorted(frame_audits, key=lambda item: item["frame_index"])
    by_gid: dict[int, dict[int, tuple[float, float]]] = defaultdict(dict)
    missing_by_gid: dict[int, list[int]] = defaultdict(list)
    for rec in ordered:
        fi = rec["frame_index"]
        present: dict[int, tuple[float, float]] = {}
        for shape in rec["shapes"]:
            if shape["group_id"] is not None:
                present[shape["group_id"]] = _frame_center(shape)
        for gid, center in present.items():
            by_gid[gid][fi] = center
        all_gids = sorted(
            {shape["group_id"] for item in ordered for shape in item["shapes"] if shape["group_id"] is not None}
        )
        for gid in all_gids:
            if gid not in present:
                missing_by_gid[gid].append(fi)
    hints: list[dict[str, Any]] = []
    for left, right in zip(ordered, ordered[1:]):
        a, b = left["frame_index"], right["frame_index"]
        dt = b - a
        if dt > max_dt:
            continue
        left_map = {shape["group_id"]: shape for shape in left["shapes"] if shape["group_id"] is not None}
        right_map = {shape["group_id"]: shape for shape in right["shapes"] if shape["group_id"] is not None}
        for gid in sorted(set(left_map) & set(right_map)):
            c1 = _frame_center(left_map[gid])
            c2 = _frame_center(right_map[gid])
            shift = math.hypot(c2[0] - c1[0], c2[1] - c1[1])
            if shift > threshold_px:
                hints.append(
                    {
                        "kind": "large_center_shift_between_adjacent_candidate_frames",
                        "from_frame": a,
                        "to_frame": b,
                        "dt_frames": dt,
                        "group_id": gid,
                        "center_shift_px": round(shift, 1),
                        "threshold_px": threshold_px,
                    }
                )
    return {
        "heuristic": f"相邻候选帧 dt<={max_dt} 且同 group_id bbox 中心位移 > {threshold_px}px 仅作提示",
        "large_shift_hints": hints,
        "missing_group_id_frames_by_gid": {str(gid): sorted(frames) for gid, frames in sorted(missing_by_gid.items())},
        "note": "跨帧提示为启发式检查，不构成身份错误结论；不自动修改任何标注。",
    }


def _aggregate_audits(audits: Sequence[dict[str, Any]], total_scanned: int) -> dict[str, Any]:
    state_counts = Counter(item["state"] for item in audits)
    issue_counts = Counter(issue["kind"] for item in audits for issue in item["issues"])
    missing_fields = [field for item in audits for field in item["missing_fields"]]
    bbox_oob = [item for rec in audits for item in rec["bbox_oob"]]
    issues = [{"frame_index": rec["frame_index"], **issue} for rec in audits for issue in rec["issues"]]
    incomplete_frames = sorted(rec["frame_index"] for rec in audits if not rec["complete"])
    not_reviewed_frames = sorted(rec["frame_index"] for rec in audits if not rec["reviewed"])
    checked_true_but_incomplete = sorted(rec["frame_index"] for rec in audits if rec["checked_true_but_incomplete"])
    shape_count_dist = Counter(rec["shape_count"] for rec in audits)
    total_shapes = sum(rec["shape_count"] for rec in audits)
    gid_dist = Counter()
    vis_dist = Counter()
    occ_dist = Counter()
    image_dist = Counter()
    multi_source_count = 0
    implicit_unknown = {"visibility": 0, "occluded_by": 0}
    for rec in audits:
        image_dist["/".join(rec["image_flag_active"]) or "MISSING"] += 1
        for shape in rec["shapes"]:
            gid_dist[str(shape["group_id"]) if shape["group_id"] is not None else "null"] += 1
            vis_dist["/".join(shape["visibility_active"]) or "MISSING"] += 1
            if not shape["occluded_by_filled"]:
                occ_dist["MISSING"] += 1
            elif shape["occluded_by_value"] is None:
                occ_dist["none"] += 1
            elif isinstance(shape["occluded_by_value"], list):
                occ_dist["+".join(shape["occluded_by_value"])] += 1
            else:
                occ_dist[str(shape["occluded_by_value"])] += 1
            if shape["occluded_by_multi_source"]:
                multi_source_count += 1
            if shape["visibility_active"] == ["unknown"]:
                implicit_unknown["visibility"] += 1
            if "unknown" in shape["occluded_by_tokens"]:
                implicit_unknown["occluded_by"] += 1
    hard_issue_kinds = {
        "bbox_out_of_bounds",
        "duplicate_group_id",
        "self_occluded_by",
        "dangling_occluded_by",
        "illegal_multi_occluded_by",
        "invalid_visibility_multiple",
        "invalid_flag_keys",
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
    hard_issues = [issue for issue in issues if issue["kind"] in hard_issue_kinds]
    strict_reasons: list[str] = []
    if state_counts.get("reviewed", 0) != len(audits):
        strict_reasons.append(f"非全部 reviewed：{dict(state_counts)}；未达到完整+已复核帧={not_reviewed_frames}")
    if missing_fields:
        strict_reasons.append(f"缺失属性字段 {len(missing_fields)} 项（按原生字段完整性，不视为已确认）")
    if bbox_oob:
        strict_reasons.append(f"bbox 越界 {len(bbox_oob)} 处")
    if hard_issues:
        strict_reasons.append(f"字段/引用/重复身份硬问题 {len(hard_issues)} 项")
    if len(audits) != total_scanned:
        strict_reasons.append(f"审计帧数 {len(audits)} != 扫描帧数 {total_scanned}")
    return {
        "total_frames": len(audits),
        "total_scanned_frames": total_scanned,
        "state_counts": dict(state_counts),
        "reviewed_frames": sorted(rec["frame_index"] for rec in audits if rec["reviewed"]),
        "reviewed_count": sum(1 for rec in audits if rec["reviewed"]),
        "complete_count": sum(1 for rec in audits if rec["complete"]),
        "incomplete_frames": incomplete_frames,
        "not_reviewed_frames": not_reviewed_frames,
        "checked_true_but_incomplete_frames": checked_true_but_incomplete,
        "total_objects": total_shapes,
        "shape_count_distribution": {str(k): v for k, v in sorted(shape_count_dist.items())},
        "frames_object_count_not_3": sorted(rec["frame_index"] for rec in audits if rec["shape_count"] != 3),
        "attribute_distribution": {
            "group_id": dict(sorted(gid_dist.items())),
            "visibility": dict(sorted(vis_dist.items())),
            "occluded_by": dict(sorted(occ_dist.items())),
            "image_flag": dict(sorted(image_dist.items())),
            "occluded_by_multi_source_shapes": multi_source_count,
            "explicit_unknown_counts": implicit_unknown,
        },
        "missing_fields_count": len(missing_fields),
        "missing_fields": missing_fields,
        "bbox_oob_count": len(bbox_oob),
        "bbox_oob": bbox_oob,
        "issue_counts": dict(sorted(issue_counts.items())),
        "hard_issue_count": len(hard_issues),
        "hard_issues": hard_issues,
        "all_issues": issues,
        "strict_acceptance_passed": not strict_reasons,
        "strict_acceptance_reasons": strict_reasons,
        "note": "严格口径：原生 group_id/visibility/occluded_by/Image Flags 缺失不算人工确认；checked=true 但字段不完整不视为已复核。",
    }


def scan_directory_states(directory: Path) -> dict[str, Any]:
    entries = []
    state_counts: Counter[str] = Counter()
    for path in sorted(directory.glob("*.json")):
        frame_index = _frame_index_from_stem(path.stem)
        data = _read_json(path)
        state = classify_frame_state(data)["state"]
        state_counts[state] += 1
        entries.append(
            {
                "frame_index": frame_index,
                "filename": path.name,
                "sha256": sha256_file(path),
                "state": state,
                "checked": data.get("checked"),
                "shape_count": len(data.get("shapes") or []),
            }
        )
    entries.sort(key=lambda item: item["frame_index"])
    return {
        "directory": str(directory),
        "json_count": len(entries),
        "png_count": len(list(directory.glob("*.png"))),
        "state_counts": dict(state_counts),
        "reviewed_frames": [item["frame_index"] for item in entries if item["state"] == "reviewed"],
        "partial_frames": [item["frame_index"] for item in entries if item["state"] == "partial_human"],
        "unannotated_frames": [item["frame_index"] for item in entries if item["state"] == "unannotated"],
        "entries": entries,
    }


def prepare_and_merge(
    *,
    source_dir: Path,
    b16_dir: Path,
    metadata_path: Path,
    b16_manifest_path: Path,
    backup_dir: Path,
    output_dir: Path,
    expected_total: int = EXPECTED_TOTAL_FRAMES,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """备份最新人工标注到 backup_dir，并在 output_dir/images 合并 48 PNG+JSON（拒绝覆盖）。"""
    _ensure_new_dir(backup_dir)
    _ensure_new_dir(output_dir)
    if (
        backup_dir.resolve() == output_dir.resolve()
        or backup_dir.resolve() in output_dir.resolve().parents
        or output_dir.resolve() in backup_dir.resolve().parents
    ):
        raise AcceptanceError("backup_dir 与 output_dir 不能相同或互相嵌套")

    metadata = _read_json(metadata_path)
    frame_metas = metadata.get("frames")
    if not isinstance(frame_metas, list) or not frame_metas:
        raise AcceptanceError("元数据 frames 缺失或为空")
    meta_by_index: dict[int, dict[str, Any]] = {}
    for frame_meta in frame_metas:
        fi = int(frame_meta["frame_index"])
        if fi in meta_by_index:
            raise AcceptanceError(f"元数据帧号重复: {fi}")
        meta_by_index[fi] = frame_meta
    expected_indices = sorted(meta_by_index)
    if len(expected_indices) != expected_total:
        raise AcceptanceError(f"元数据帧数 {len(expected_indices)} != 预期 {expected_total}")

    b16_manifest = _read_json(b16_manifest_path)
    b16_targets = sorted(int(fi) for fi in b16_manifest.get("target_frames", []))
    if not b16_targets:
        raise AcceptanceError("B1.6 manifest 缺少 target_frames")
    if len(set(b16_targets)) != len(b16_targets):
        raise AcceptanceError("B1.6 manifest target_frames 存在重复")
    if not set(b16_targets) <= set(expected_indices):
        raise AcceptanceError("B1.6 target_frames 含元数据外帧")
    original_frames = sorted(set(expected_indices) - set(b16_targets))
    if len(original_frames) + len(b16_targets) != len(expected_indices):
        raise AcceptanceError("源 26 帧与最新 22 帧不能无重复覆盖 48 帧")

    width, height = int(metadata.get("width", 2560)), int(metadata.get("height", 1440))
    backup_dir.mkdir(parents=True, exist_ok=False)
    (backup_dir / "original_26").mkdir(parents=True, exist_ok=False)
    (backup_dir / "updated_22").mkdir(parents=True, exist_ok=False)
    output_dir.mkdir(parents=True, exist_ok=False)
    images_dir = output_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=False)

    backup_entries: list[dict[str, Any]] = []
    merge_frames: list[dict[str, Any]] = []
    origin_counts: Counter[str] = Counter()
    state_counts: Counter[str] = Counter()
    for fi in expected_indices:
        frame_meta = meta_by_index[fi]
        filename = frame_meta["filename"]
        stem = Path(filename).stem
        if stem != _frame_filename(fi):
            raise AcceptanceError(f"元数据 filename 与帧号不匹配: frame={fi}, filename={filename}")
        if fi in b16_targets:
            origin = "propagation_eating_b16"
            source_root = b16_dir
            backup_subdir = backup_dir / "updated_22"
        else:
            origin = "preannotation_batch"
            source_root = source_dir
            backup_subdir = backup_dir / "original_26"
        src_json = source_root / f"{stem}.json"
        src_png = source_root / filename
        if not src_json.is_file():
            raise AcceptanceError(f"缺少源 JSON: {src_json}")
        if not src_png.is_file():
            raise AcceptanceError(f"缺少源 PNG: {src_png}")
        png_sha = sha256_file(src_png)
        if png_sha != frame_meta.get("sha256"):
            raise AcceptanceError(f"源 PNG SHA256 与元数据不一致: {src_png}")
        src_json_sha = sha256_file(src_json)
        native = _read_json(src_json)
        state = classify_frame_state(native)["state"]
        state_counts[state] += 1
        origin_counts[origin] += 1

        backup_json = backup_subdir / f"{stem}.json"
        shutil.copy2(src_json, backup_json)
        backup_sha = sha256_file(backup_json)
        if backup_sha != src_json_sha or backup_json.read_bytes() != src_json.read_bytes():
            raise AcceptanceError(f"备份后字节不一致: {backup_json}")
        backup_entries.append(
            {
                "frame_index": fi,
                "set": "original_26" if origin == "preannotation_batch" else "updated_22",
                "origin": origin,
                "source_json": str(src_json),
                "source_json_sha256": src_json_sha,
                "source_png": str(src_png),
                "source_png_sha256": png_sha,
                "backup_json": str(backup_json),
                "backup_json_sha256": backup_sha,
                "bytes": src_json.stat().st_size,
                "verified_identical": True,
                "native_state": state,
                "checked": native.get("checked"),
            }
        )

        dst_json = images_dir / f"{stem}.json"
        dst_png = images_dir / filename
        shutil.copy2(src_json, dst_json)
        shutil.copy2(src_png, dst_png)
        if dst_json.read_bytes() != src_json.read_bytes():
            raise AcceptanceError(f"合并 JSON 字节不一致: {dst_json}")
        if dst_png.read_bytes() != src_png.read_bytes():
            raise AcceptanceError(f"合并 PNG 字节不一致: {dst_png}")
        merge_frames.append(
            {
                "frame_index": fi,
                "filename": filename,
                "origin": origin,
                "source_json": str(src_json),
                "source_json_sha256": src_json_sha,
                "source_png": str(src_png),
                "source_png_sha256": png_sha,
                "output_json": str(dst_json),
                "output_json_sha256": sha256_file(dst_json),
                "output_png": str(dst_png),
                "output_png_sha256": sha256_file(dst_png),
                "native_state": state,
                "checked": native.get("checked"),
                "shape_count": len(native.get("shapes") or []),
                "bbox_oob_count": len(audit_native_frame(fi, native, width=width, height=height)["bbox_oob"]),
            }
        )

    output_json_stems = {path.stem for path in images_dir.glob("*.json")}
    output_png_stems = {path.stem for path in images_dir.glob("*.png")}
    expected_stems = {Path(item["filename"]).stem for item in frame_metas}
    if output_json_stems != output_png_stems or output_json_stems != expected_stems:
        raise AcceptanceError(
            f"合并目录不满足 48 图片/JSON 一一对应: json={len(output_json_stems)} png={len(output_png_stems)} expected={len(expected_stems)}"
        )
    if len(output_json_stems) != expected_total or len(list(images_dir.glob("*.json"))) != expected_total:
        raise AcceptanceError("合并目录文件数量不等于预期")

    created_at = _utc_now()
    backup_manifest = {
        "schema_version": "1.0",
        "stage": "B1.7",
        "created_at_utc": created_at,
        "tool": "scripts/eating_b17_acceptance.py",
        "purpose": "备份 Eating 原 26 张完整人工标注与 B1.6 目录最新 22 张人工标注（JSON）+ PNG/SHA256 记录",
        "metadata_path": str(metadata_path),
        "metadata_sha256": sha256_file(metadata_path),
        "counts": {
            "original_26": origin_counts.get("preannotation_batch", 0),
            "updated_22": origin_counts.get("propagation_eating_b16", 0),
            "total": len(backup_entries),
        },
        "entries": backup_entries,
    }
    _write_json_exclusive(backup_dir / "backup_manifest.json", backup_manifest)

    merge_manifest = {
        "schema_version": "1.0",
        "stage": "B1.7",
        "created_at_utc": created_at,
        "tool": "scripts/eating_b17_acceptance.py",
        "video_key": "eating",
        "source_policy": "只读源目录；原 26 帧来自 preannotation_batch/eating，最新 22 帧来自 propagation_eating_b16/images；不修改任何源目录",
        "metadata_path": str(metadata_path),
        "metadata_sha256": sha256_file(metadata_path),
        "backup_manifest_path": str(backup_dir / "backup_manifest.json"),
        "backup_manifest_sha256": sha256_file(backup_dir / "backup_manifest.json"),
        "counts": {
            "frames_total": len(merge_frames),
            "json_files": len(list(images_dir.glob("*.json"))),
            "png_files": len(list(images_dir.glob("*.png"))),
            "from_preannotation_batch": origin_counts.get("preannotation_batch", 0),
            "from_propagation_eating_b16": origin_counts.get("propagation_eating_b16", 0),
            "native_state_counts": dict(state_counts),
            "duplicate_frame_indices": 0,
            "missing_frames": 0,
        },
        "frames": merge_frames,
        "note": "按用户要求合并最新人工标注原样字节；其中字段不完整/越界问题如实保留，不自动补全、不自动标记复核通过。",
    }
    _write_json_exclusive(output_dir / "merge_manifest.json", merge_manifest)
    return backup_manifest, merge_manifest


def compute_b16_effect_stats(b16_manifest_path: Path, b16_dir: Path) -> dict[str, Any]:
    """对比 B1.6 原始候选记录与最新人工标注（B1.6 目录）。"""
    manifest = _read_json(b16_manifest_path)
    frame_by_index = {int(item["frame_index"]): item for item in manifest.get("frames", [])}
    ai_stats: dict[str, Counter[str]] = {
        "group_id": Counter(),
        "visibility": Counter(),
        "occluded_by": Counter(),
    }
    ai_details: dict[str, list[dict[str, Any]]] = {"group_id": [], "visibility": [], "occluded_by": []}
    blank_stats: dict[str, Counter[str]] = {
        "group_id": Counter(),
        "visibility": Counter(),
        "occluded_by": Counter(),
    }
    blank_value_counts: dict[str, Counter[str]] = {
        "group_id": Counter(),
        "visibility": Counter(),
        "occluded_by": Counter(),
    }
    blank_locations: dict[str, list[dict[str, Any]]] = {"group_id": [], "visibility": [], "occluded_by": []}
    blank_invalid_locations: dict[str, list[dict[str, Any]]] = {"group_id": [], "visibility": [], "occluded_by": []}
    box_stats = {
        "candidate_shapes_total": 0,
        "human_shapes_total": 0,
        "unchanged_bbox": 0,
        "adjusted_bbox": 0,
        "human_added_boxes": 0,
        "human_deleted_boxes": 0,
        "adjustments": [],
    }
    from scripts.smart_attribute_preannotate import _iou

    for fi in sorted(frame_by_index):
        rec = frame_by_index[fi]
        src_json_path = Path(rec["source_json"])
        if sha256_file(src_json_path) != rec["source_json_sha256"]:
            raise AcceptanceError(f"f{fi} 原始候选源 JSON 与 B1.6 manifest 记录 SHA256 不一致: {src_json_path}")
        source = _read_json(src_json_path)
        human_path = b16_dir / f"{_frame_filename(fi)}.json"
        human = _read_json(human_path)
        src_shapes = source.get("shapes") or []
        human_shapes = human.get("shapes") or []
        attr_srcs = rec["attribute_sources"]["shapes"]
        if len(src_shapes) != len(human_shapes) or len(src_shapes) != len(attr_srcs):
            raise AcceptanceError(f"f{fi} 原始候选与最新人工 shape 数不一致")
        final_gids = rec["predictions_evidence"]["final_gids"]
        for index, (src_shape, human_shape, attr_src) in enumerate(zip(src_shapes, human_shapes, attr_srcs)):
            human_flags = human_shape.get("flags") or {}
            human_gid = human_shape.get("group_id")
            human_gid_token = (
                f"cat_{human_gid:02d}" if isinstance(human_gid, int) and not isinstance(human_gid, bool) else "MISSING"
            )
            human_vis_list, human_vis = _visibility_value(human_flags)
            human_vis_token = (
                human_vis if human_vis is not None else ("MISSING" if not human_vis_list else "/".join(human_vis_list))
            )
            human_occ_tokens = _occluded_by_tokens(human_flags)
            human_occ_norm = _apply_occ_normalized(_occluded_by_value(human_occ_tokens))
            human_values = {
                "group_id": human_gid_token,
                "visibility": human_vis_token,
                "occluded_by": human_occ_norm,
            }
            for field in ("group_id", "visibility", "occluded_by"):
                source_kind = attr_src["sources"].get(field)
                if source_kind == "ai_candidate":
                    if field == "group_id":
                        final_gid = final_gids[index]
                        cand_value = (
                            f"cat_{int(final_gid):02d}"
                            if isinstance(final_gid, int) and not isinstance(final_gid, bool)
                            else "MISSING"
                        )
                    elif field == "visibility":
                        cand_value = attr_src.get("propagated_values", {}).get("visibility", "MISSING")
                    else:
                        cand_value = _apply_occ_normalized(attr_src.get("propagated_values", {}).get("occluded_by"))
                    human_value = human_values[field]
                    if human_value == "MISSING" or (field == "group_id" and human_value is None):
                        status = "missing_after"
                    elif cand_value == human_value:
                        status = "retained"
                    else:
                        status = "modified"
                    ai_stats[field][status] += 1
                    ai_details[field].append(
                        {
                            "frame_index": fi,
                            "shape_index": index,
                            "candidate": cand_value,
                            "human_latest": human_value if human_value != "MISSING" else None,
                            "status": status,
                        }
                    )
                elif source_kind == "unfilled":
                    human_value = human_values[field]
                    if field == "group_id":
                        fill_state = "still_blank" if human_gid_token == "MISSING" else "filled_valid"
                    elif field == "visibility":
                        if not human_vis_list:
                            fill_state = "still_blank"
                        elif len(human_vis_list) == 1:
                            fill_state = "filled_valid"
                        else:
                            fill_state = "invalid_value"
                    else:
                        tokens = human_occ_tokens
                        if not tokens:
                            fill_state = "still_blank"
                        elif len(tokens) == 1:
                            token = tokens[0]
                            fill_state = (
                                "filled_valid"
                                if token in {"none", "unknown", "other"} or CAT_TOKEN_RE.fullmatch(token)
                                else "invalid_value"
                            )
                        elif "none" in tokens or "unknown" in tokens:
                            fill_state = "invalid_value"
                        elif all(token == "other" or CAT_TOKEN_RE.fullmatch(token) for token in tokens):
                            fill_state = "filled_valid"
                        else:
                            fill_state = "invalid_value"
                    if fill_state == "still_blank":
                        blank_stats[field]["still_blank"] += 1
                        blank_locations[field].append({"frame_index": fi, "shape_index": index})
                    elif fill_state == "invalid_value":
                        blank_stats[field]["invalid_value"] += 1
                        blank_invalid_locations[field].append(
                            {"frame_index": fi, "shape_index": index, "value": human_value}
                        )
                    else:
                        blank_stats[field]["filled_by_human"] += 1
                        if field == "group_id":
                            blank_value_counts[field][human_value] += 1
                        elif field == "visibility":
                            blank_value_counts[field][str(human_value)] += 1
                        else:
                            blank_value_counts[field][str(human_value)] += 1

        src_boxes = [bbox_of_shape(shape) for shape in src_shapes]
        human_boxes = [bbox_of_shape(shape) for shape in human_shapes]
        box_stats["candidate_shapes_total"] += len(src_boxes)
        box_stats["human_shapes_total"] += len(human_boxes)
        used_human: set[int] = set()
        for src_index, src_box in enumerate(src_boxes):
            best = max(
                (
                    (_iou(src_box, human_box), human_index)
                    for human_index, human_box in enumerate(human_boxes)
                    if human_index not in used_human
                ),
                default=(0.0, None),
            )
            best_iou, human_index = best
            if human_index is None or best_iou < 0.05:
                box_stats["human_deleted_boxes"] += 1
                continue
            used_human.add(human_index)
            human_box = human_boxes[human_index]
            same = all(abs(a - b) < 1e-9 for a, b in zip(src_box, human_box))
            if same:
                box_stats["unchanged_bbox"] += 1
            else:
                box_stats["adjusted_bbox"] += 1
                box_stats["adjustments"].append(
                    {
                        "frame_index": fi,
                        "source_shape_index": src_index,
                        "human_shape_index": human_index,
                        "iou": round(best_iou, 4),
                        "source_bbox": src_box,
                        "human_bbox": human_box,
                        "max_coordinate_delta": round(max(abs(a - b) for a, b in zip(src_box, human_box)), 4),
                        "source_group_id": src_shapes[src_index].get("group_id"),
                        "human_group_id": human_shapes[human_index].get("group_id"),
                    }
                )
        box_stats["human_added_boxes"] += len(human_boxes) - len(used_human)

    ai_total = sum(sum(counter.values()) for counter in ai_stats.values())
    ai_retained = sum(counter.get("retained", 0) for counter in ai_stats.values())
    ai_modified = sum(counter.get("modified", 0) for counter in ai_stats.values())
    ai_missing_after = sum(counter.get("missing_after", 0) for counter in ai_stats.values())
    blank_total = sum(sum(counter.values()) for counter in blank_stats.values())
    blank_filled = sum(counter.get("filled_by_human", 0) for counter in blank_stats.values())
    blank_invalid = sum(counter.get("invalid_value", 0) for counter in blank_stats.values())
    blank_still = sum(counter.get("still_blank", 0) for counter in blank_stats.values())
    per_field: dict[str, Any] = {}
    for field in ("group_id", "visibility", "occluded_by"):
        total = sum(ai_stats[field].values())
        retained = ai_stats[field].get("retained", 0)
        modified = ai_stats[field].get("modified", 0)
        missing_after = ai_stats[field].get("missing_after", 0)
        filled = blank_stats[field].get("filled_by_human", 0)
        invalid = blank_stats[field].get("invalid_value", 0)
        still = blank_stats[field].get("still_blank", 0)
        per_field[field] = {
            "ai_filled_total": total,
            "retained": retained,
            "modified": modified,
            "missing_after": missing_after,
            "consistency_rate_all_ai": round(retained / total, 4) if total else None,
            "consistency_rate_retained_plus_modified": round(retained / (retained + modified), 4)
            if (retained + modified)
            else None,
            "original_blank_total": filled + invalid + still,
            "original_blank_filled_by_human": filled,
            "original_blank_filled_valid": filled,
            "original_blank_invalid_value": invalid,
            "original_blank_still_blank": still,
            "original_blank_filled_values": dict(sorted(blank_value_counts[field].items())),
            "original_blank_still_blank_locations": blank_locations[field],
            "original_blank_invalid_value_locations": blank_invalid_locations[field],
        }
    return {
        "source": "B1.6 propagation_manifest.json + preannotation_batch source JSON (候选原始记录) vs propagation_eating_b16/images 最新人工标注",
        "important_note": "一致率仅表示人工最终标注与 B1.6 候选相同，不等同于检测模型准确率，也不能替代人工真值复核。",
        "ai_filled": {
            "total": ai_total,
            "retained": ai_retained,
            "modified": ai_modified,
            "missing_after": ai_missing_after,
            "retention_rate": round(ai_retained / ai_total, 4) if ai_total else None,
            "per_field": per_field,
            "details": ai_details,
        },
        "original_blank": {
            "total": blank_total,
            "filled_by_human": blank_filled,
            "filled_valid": blank_filled,
            "invalid_value": blank_invalid,
            "still_blank": blank_still,
            "fill_rate": round(blank_filled / blank_total, 4) if blank_total else None,
            "fill_rate_including_invalid": round((blank_filled + blank_invalid) / blank_total, 4)
            if blank_total
            else None,
        },
        "boxes": box_stats,
        "expected_totals_reference": {"ai_filled_total_expected": 95, "original_blank_total_expected": 73},
    }


def conversion_diagnostics(images_dir: Path, metadata_path: Path) -> dict[str, Any]:
    """运行现有转换/校验逻辑做只读诊断；临时收边仅用于诊断，不改任何源/输出文件。"""
    metadata = _read_json(metadata_path)
    frame_metas = {int(item["frame_index"]): item for item in metadata["frames"]}
    annotator = "b17_acceptance_diagnostic"

    direct_error = None
    try:
        annotation, report = convert_native_annotations(
            images_dir, metadata_path, annotator=annotator, allow_missing_native=False
        )
        direct = {"ok": True, "report": report, "frames": len(annotation.get("frames", []))}
    except ConversionError as exc:
        direct_error = str(exc)
        direct = {"ok": False, "error": direct_error}

    per_frame_errors: list[dict[str, Any]] = []
    converted_frames = 0
    converted_objects = 0
    for fi in sorted(frame_metas):
        native_path = images_dir / f"{_frame_filename(fi)}.json"
        native = _read_json(native_path)
        frame_warnings: list[str] = []
        try:
            _frame, count = _convert_native_frame(
                native,
                metadata=metadata,
                frame_meta=frame_metas[fi],
                annotator=annotator,
                warnings=frame_warnings,
            )
            converted_frames += 1
            converted_objects += count
        except ConversionError as exc:
            per_frame_errors.append({"frame_index": fi, "error": str(exc)})

    temp_clamps: list[dict[str, Any]] = []
    sanitized_convert: dict[str, Any] | None = None
    sanitized_validator: dict[str, Any] | None = None
    width, height = int(metadata.get("width", 2560)), int(metadata.get("height", 1440))
    if direct_error:
        with tempfile.TemporaryDirectory(prefix="b17_diag_") as tmp:
            tmp_dir = Path(tmp)
            for frame_meta in metadata["frames"]:
                fi = int(frame_meta["frame_index"])
                stem = Path(frame_meta["filename"]).stem
                native = _read_json(images_dir / f"{stem}.json")
                patched = copy.deepcopy(native)
                for shape_index, shape in enumerate(patched.get("shapes") or []):
                    for point_index, point in enumerate(shape.get("points") or []):
                        new_x, new_y = point
                        if new_x > width:
                            new_x = float(width)
                        if new_y > height:
                            new_y = float(height)
                        if new_x < 0:
                            new_x = 0.0
                        if new_y < 0:
                            new_y = 0.0
                        if new_x != point[0] or new_y != point[1]:
                            temp_clamps.append(
                                {
                                    "frame_index": fi,
                                    "shape_index": shape_index,
                                    "point_index": point_index,
                                    "original": list(point),
                                    "temp_value": [new_x, new_y],
                                }
                            )
                            point[0], point[1] = new_x, new_y
                (tmp_dir / f"{stem}.json").write_text(
                    json.dumps(patched, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            try:
                annotation, report = convert_native_annotations(
                    tmp_dir, metadata_path, annotator=annotator, allow_missing_native=False
                )
                sanitized_convert = {"ok": True, "report": report}
                validation_result = validate_annotations(
                    annotation,
                    metadata,
                    require_complete=True,
                    require_reviewed=True,
                )
                sanitized_validator = {
                    "ok": validation_result.ok,
                    "status": validation_result.status,
                    "total_frames": validation_result.total_frames,
                    "blank_frames": validation_result.blank_frames,
                    "annotated_frames": validation_result.annotated_frames,
                    "reviewed_frames": validation_result.reviewed_frames,
                    "errors": validation_result.errors,
                    "warnings": validation_result.warnings,
                }
            except ConversionError as exc:
                sanitized_convert = {"ok": False, "error": str(exc)}
    return {
        "direct_converter_attempt": direct,
        "per_frame_conversion": {
            "frames_converted_ok": converted_frames,
            "objects_converted_ok": converted_objects,
            "errors": per_frame_errors,
        },
        "diagnostic_only_temp_bbox_clamp": {
            "used": bool(direct_error),
            "note": "仅在临时副本内把越界右边界/下边界收至图像边界以让现有转换器继续诊断；未修改源目录、合并输出或任何人工原件；该诊断结果不能作为验收通过依据。",
            "clamps": temp_clamps,
            "converter": sanitized_convert,
            "validator_require_complete_require_reviewed": sanitized_validator,
        },
    }


def verify_source_batch_against_b16_backup(backup_manifest_path: Path) -> dict[str, Any]:
    if not backup_manifest_path.is_file():
        return {"checked": False, "reason": f"备份 manifest 不存在: {backup_manifest_path}"}
    manifest = _read_json(backup_manifest_path)
    files = manifest.get("files", [])
    changed = []
    missing = []
    for item in files:
        path = Path(item["source_path"])
        if not path.is_file():
            missing.append(str(path))
        elif sha256_file(path) != item.get("source_sha256"):
            changed.append(str(path))
    return {
        "checked": True,
        "manifest": str(backup_manifest_path),
        "manifest_sha256": sha256_file(backup_manifest_path),
        "total_files": len(files),
        "missing_count": len(missing),
        "changed_count": len(changed),
        "all_match": not changed and not missing,
    }


def run_b17_acceptance(
    *,
    source_dir: Path = SOURCE_EATING_DIR,
    b16_dir: Path = B16_EATING_DIR,
    metadata_path: Path = METADATA_PATH,
    b16_manifest_path: Path = B16_MANIFEST_PATH,
    b16_backup_manifest_path: Path = B16_BACKUP_MANIFEST_PATH,
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, Any]:
    scan_before = {
        "preannotation_batch_eating": scan_directory_states(source_dir),
        "propagation_eating_b16": scan_directory_states(b16_dir),
    }
    source_batch_check = verify_source_batch_against_b16_backup(b16_backup_manifest_path)
    backup_manifest, merge_manifest = prepare_and_merge(
        source_dir=source_dir,
        b16_dir=b16_dir,
        metadata_path=metadata_path,
        b16_manifest_path=b16_manifest_path,
        backup_dir=backup_dir,
        output_dir=output_dir,
        expected_total=EXPECTED_TOTAL_FRAMES,
    )
    metadata = _read_json(metadata_path)
    width, height = int(metadata.get("width", 2560)), int(metadata.get("height", 1440))
    images_dir = output_dir / "images"
    frame_audits: list[dict[str, Any]] = []
    for frame_meta in sorted(metadata["frames"], key=lambda item: int(item["frame_index"])):
        fi = int(frame_meta["frame_index"])
        data = _read_json(images_dir / f"{_frame_filename(fi)}.json")
        frame_audits.append(audit_native_frame(fi, data, width=width, height=height))
    audit_summary = _aggregate_audits(frame_audits, EXPECTED_TOTAL_FRAMES)
    audit_summary["cross_frame_identity_hints"] = compute_cross_frame_hints(frame_audits)
    audit_summary["per_frame"] = frame_audits
    audit_summary["scan_before_merge"] = {
        "preannotation_batch_eating": {
            key: scan_before["preannotation_batch_eating"][key]
            for key in (
                "directory",
                "json_count",
                "png_count",
                "state_counts",
                "reviewed_frames",
                "partial_frames",
                "unannotated_frames",
            )
        },
        "propagation_eating_b16": {
            key: scan_before["propagation_eating_b16"][key]
            for key in (
                "directory",
                "json_count",
                "png_count",
                "state_counts",
                "reviewed_frames",
                "partial_frames",
                "unannotated_frames",
            )
        },
    }
    audit = {
        "schema_version": "1.0",
        "stage": "B1.7",
        "created_at_utc": _utc_now(),
        "tool": "scripts/eating_b17_acceptance.py",
        "video_key": "eating",
        "not_ground_truth_mutation": True,
        "metadata_path": str(metadata_path),
        "metadata_sha256": sha256_file(metadata_path),
        "backup_manifest_path": str(backup_dir / "backup_manifest.json"),
        "backup_manifest_sha256": sha256_file(backup_dir / "backup_manifest.json"),
        "merge_manifest_path": str(output_dir / "merge_manifest.json"),
        "merge_manifest_sha256": sha256_file(output_dir / "merge_manifest.json"),
        "source_batch_143_vs_b16_backup": source_batch_check,
        "backup_counts": backup_manifest["counts"],
        "merge_counts": merge_manifest["counts"],
        "native_audit": audit_summary,
        "b16_effect_stats": compute_b16_effect_stats(b16_manifest_path, b16_dir),
        "conversion_diagnostics": conversion_diagnostics(images_dir, metadata_path),
    }
    _write_json_exclusive(output_dir / "acceptance_audit.json", audit)
    return audit


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage B1.7 Eating 最新人工标注扫描、备份、合并与完整性审计")
    parser.add_argument("--backup-dir", default=str(DEFAULT_BACKUP_DIR))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--source-dir", default=str(SOURCE_EATING_DIR))
    parser.add_argument("--b16-dir", default=str(B16_EATING_DIR))
    parser.add_argument("--metadata", default=str(METADATA_PATH))
    parser.add_argument("--b16-manifest", default=str(B16_MANIFEST_PATH))
    parser.add_argument("--b16-backup-manifest", default=str(B16_BACKUP_MANIFEST_PATH))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        audit = run_b17_acceptance(
            source_dir=Path(args.source_dir),
            b16_dir=Path(args.b16_dir),
            metadata_path=Path(args.metadata),
            b16_manifest_path=Path(args.b16_manifest),
            b16_backup_manifest_path=Path(args.b16_backup_manifest),
            backup_dir=Path(args.backup_dir),
            output_dir=Path(args.output_dir),
        )
    except (AcceptanceError, ConversionError, OSError, ValueError, KeyError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    summary = {
        "stage": "B1.7",
        "video_key": "eating",
        "backup_manifest": str(Path(args.backup_dir) / "backup_manifest.json"),
        "merge_manifest": str(Path(args.output_dir) / "merge_manifest.json"),
        "audit": str(Path(args.output_dir) / "acceptance_audit.json"),
        "native_state_counts": audit["native_audit"]["state_counts"],
        "missing_fields_count": audit["native_audit"]["missing_fields_count"],
        "bbox_oob_count": audit["native_audit"]["bbox_oob_count"],
        "hard_issue_count": audit["native_audit"]["hard_issue_count"],
        "strict_acceptance_passed": audit["native_audit"]["strict_acceptance_passed"],
        "strict_acceptance_reasons": audit["native_audit"]["strict_acceptance_reasons"],
        "ai_filled_retained": audit["b16_effect_stats"]["ai_filled"]["retained"],
        "ai_filled_total": audit["b16_effect_stats"]["ai_filled"]["total"],
        "original_blank_filled": audit["b16_effect_stats"]["original_blank"]["filled_by_human"],
        "original_blank_total": audit["b16_effect_stats"]["original_blank"]["total"],
        "not_ground_truth": True,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
