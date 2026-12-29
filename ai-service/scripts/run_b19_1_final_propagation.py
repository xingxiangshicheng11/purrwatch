"""Stage B1.9.1：关键帧重新验收与最终属性传播。

- 先备份最新全部原生 JSON（不覆盖 B1.9 备份）；
- 在当前源只读的前提下创建独立修复工作副本，仅执行两处授权 bbox 右边界修复：
    Multiple_cats f245 shapes[0] (group_id=2) x2: 1080.9812 -> 1080.0
    partially_blocked f568 shapes[2] (group_id=5) x2: 3840.0833333333335 -> 3840.0
- 复用 B1.9 泛化模块进行严格关键帧验收、逐关键帧留出验证、AI vs 人工 bbox 差异、风险排序；
- Multiple_cats 通过验收且验证达到事先门槛时生成 42 张候选目录；
- partially_blocked 若仍不可靠则不再生成候选，生成独立人工标注工作目录（36 张未完整帧）；
- 不修改源文件/历史输出/Eating 最终验收结果；不执行 Git 写操作；不启动 B2。
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Sequence

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from app.tracking_main import DEFAULT_CONFIG_PATH, load_tracking_config  # noqa: E402
from scripts.convert_xanylabeling_annotations import (  # noqa: E402
    ConversionError,
    _convert_native_frame,
    convert_native_annotations,
)
from scripts.eating_b17_1_final_acceptance import _diff_paths  # noqa: E402
from scripts.eating_b17_acceptance import sha256_file  # noqa: E402
from scripts.multi_video_attribute_propagation import (  # noqa: E402
    VideoSpec,
    assess_boxes_vs_tracking,
    assess_pending_frames,
    build_anchor_track_map,
    copy_backup_native_json,
    evaluate_candidate_gate,
    frame_attr_record,
    frame_shape_attrs_complete,
    load_video_records,
    merge_candidate_frame,
    propagate_frame_attributes,
    raw_ai_box_diff,
    read_json,
    run_leave_one_keyframe_out_validation,
    strict_audit_keyframes,
    utc_now,
    write_json_exclusive,
)
from scripts.preannotate_occlusion_frames import verify_official_model  # noqa: E402
from scripts.smart_attribute_preannotate import track_full_video  # noqa: E402

AI_OUTPUTS = AI_SERVICE_ROOT / "outputs"
PREANNOTATION_BATCH = AI_OUTPUTS / "preannotation_batch"
BACKUP_B19_1_DIR = AI_OUTPUTS / "preannotation_batch_backup_b19_1"
WORKING_COPY_DIR = AI_OUTPUTS / "b19_1_repaired_working_copy"
ANALYSIS_DIR = AI_OUTPUTS / "b19_1_final_propagation"
TRIAL_MANIFEST = AI_OUTPUTS / "preannotation_trial" / "preannotation_manifest.json"
B16_BACKUP_DIR = AI_OUTPUTS / "preannotation_batch_backup_b16"
EATING_FINAL_DIR = AI_OUTPUTS / "eating_reviewed_b17_2"

CANDIDATE_MULTIPLE_DIR = AI_OUTPUTS / "propagation_multiple_cats_b19_1"
MANUAL_MULTIPLE_DIR = AI_OUTPUTS / "manual_multiple_cats_b19_1"
MANUAL_PARTIAL_DIR = AI_OUTPUTS / "manual_partially_blocked_b19_1"

# 预期关键帧：Multiple_cats 核心 6 帧（f20 为可选补充，实际未标注，按待处理统计）；
# partially_blocked 纳入新增 f95/f190（f95 若异常将如实记录并可能触发人工目录回退）。
VIDEO_CONFIG: dict[str, dict[str, Any]] = {
    "Multiple_cats": {
        "metadata": AI_OUTPUTS / "occlusion_study" / "metadata" / "Multiple_cats.json",
        "source_dir": PREANNOTATION_BATCH / "Multiple_cats" / "images",
        "expected_keyframes": (88, 122, 173, 209, 245, 254),
        "optional_keyframes": (20,),
        "working_dir": WORKING_COPY_DIR / "Multiple_cats" / "images",
        "repair": {"frame_index": 245, "shape_index": 0, "group_id": 2},
    },
    "partially_blocked": {
        "metadata": AI_OUTPUTS / "occlusion_study" / "metadata" / "partially_blocked.json",
        "source_dir": PREANNOTATION_BATCH / "partially_blocked" / "images",
        "expected_keyframes": (17, 19, 55, 95, 141, 146, 190, 285, 386, 485, 568, 662),
        "optional_keyframes": (),
        "working_dir": WORKING_COPY_DIR / "partially_blocked" / "images",
        "repair": {"frame_index": 568, "shape_index": 2, "group_id": 5},
    },
}

REQUIRED_HEAVY_FILES_OUTSIDE = [
    Path(
        os.environ.get(
            "PURRWATCH_DESKTOP_WEIGHTS",
            str(Path(__file__).resolve().parents[1] / "weights" / "yolo26n_cat.pt"),
        )
    ),
]


def _protected_hashes() -> dict[str, str | None]:
    paths: dict[str, Path] = {
        "weights": REQUIRED_HEAVY_FILES_OUTSIDE[0],
        "tracking_config": DEFAULT_CONFIG_PATH,
        "eating_final_merge": EATING_FINAL_DIR / "merge_manifest.json",
        "eating_final_audit": EATING_FINAL_DIR / "acceptance_audit.json",
        "eating_final_converted": EATING_FINAL_DIR / "converted" / "eating.json",
        "template_multiple": AI_OUTPUTS / "occlusion_study" / "annotations" / "Multiple_cats.json",
        "template_partial": AI_OUTPUTS / "occlusion_study" / "annotations" / "partially_blocked.json",
        "template_eating": AI_OUTPUTS / "occlusion_study" / "annotations" / "eating.json",
        "f386_json": AI_OUTPUTS
        / "occlusion_study"
        / "xanylabeling_trial"
        / "images"
        / "Multiple_cats_are_partially_blocked_frame_000386.json",
        "f386_png": AI_OUTPUTS
        / "occlusion_study"
        / "xanylabeling_trial"
        / "images"
        / "Multiple_cats_are_partially_blocked_frame_000386.png",
        "f386_converted": AI_OUTPUTS / "occlusion_study" / "xanylabeling_trial" / "converted_trial.json",
        "b19_backup_manifest": AI_OUTPUTS / "preannotation_batch_backup_b19" / "backup_manifest.json",
        "b19_run_manifest": AI_OUTPUTS / "b19_multi_video_propagation" / "run_manifest.json",
    }
    return {key: sha256_file(path) if path.is_file() else None for key, path in paths.items()}


def _apply_repair(
    native: dict[str, Any],
    frame_index: int,
    repair: dict[str, Any],
    *,
    width: int,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    if int(repair["frame_index"]) != frame_index:
        return json.loads(json.dumps(native)), None
    patched = json.loads(json.dumps(native))
    shape_index = int(repair["shape_index"])
    shapes = patched.get("shapes") or []
    if shape_index >= len(shapes):
        raise RuntimeError(f"f{frame_index} 授权修复失败: shapes[{shape_index}] 不存在")
    shape = shapes[shape_index]
    if shape.get("group_id") != repair["group_id"]:
        raise RuntimeError(
            f"f{frame_index} shapes[{shape_index}] group_id={shape.get('group_id')!r} != 授权 {repair['group_id']}"
        )
    if shape.get("shape_type") != "rectangle":
        raise RuntimeError(f"f{frame_index} shapes[{shape_index}] 非 rectangle")
    points = shape.get("points") or []
    changes = []
    for point_index, point in enumerate(points):
        if len(point) == 2 and float(point[0]) > width:
            before = list(point)
            point[0] = float(width)
            changes.append({"point_index": point_index, "before": before, "after": list(point)})
    if not changes:
        return patched, None
    diffs = _diff_paths(native, patched)
    expected = {f"shapes[{shape_index}].points[{change['point_index']}][0]" for change in changes}
    actual = {path for path, _a, _b in diffs}
    if actual != expected:
        raise RuntimeError(f"f{frame_index} 授权修复产生非预期差异: {[p for p, _a, _b in diffs]}")
    record = {
        "frame_index": frame_index,
        "shape_index": shape_index,
        "group_id": repair["group_id"],
        "authorized_x_after": float(width),
        "changed_points": changes,
        "changed_json_paths": sorted(actual),
        "only_authorized_fields_changed": True,
    }
    return patched, record


def prepare_backup_and_working_copy(backup_dir: Path, working_copy_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    if backup_dir.exists():
        raise RuntimeError(f"备份目录已存在，拒绝覆盖: {backup_dir}")
    if working_copy_dir.exists():
        raise RuntimeError(f"工作副本目录已存在，拒绝覆盖: {working_copy_dir}")
    backup_manifest = copy_backup_native_json(PREANNOTATION_BATCH, backup_dir, expected_total=143)
    working_copy_dir.mkdir(parents=True, exist_ok=False)
    working_entries: list[dict[str, Any]] = []
    repair_records: list[dict[str, Any]] = []
    for key, cfg in VIDEO_CONFIG.items():
        source_dir: Path = cfg["source_dir"]
        dst_dir: Path = cfg["working_dir"]
        dst_dir.mkdir(parents=True, exist_ok=False)
        metadata = read_json(cfg["metadata"])
        width = int(metadata["width"])
        height = int(metadata["height"])
        for frame_meta in metadata["frames"]:
            fi = int(frame_meta["frame_index"])
            filename = frame_meta["filename"]
            stem = Path(filename).stem
            src_json = source_dir / f"{stem}.json"
            raw_bytes = src_json.read_bytes()
            raw_text = raw_bytes.decode("utf-8")
            native = json.loads(raw_text)
            dst_json = dst_dir / f"{stem}.json"
            repair_record = None
            if fi == int(cfg["repair"]["frame_index"]):
                patched, repair_record = _apply_repair(native, fi, cfg["repair"], width=width)
                if repair_record is not None:
                    newline = "\r\n" if "\r\n" in raw_text else "\n"
                    trailing = raw_text[len(raw_text.rstrip("\r\n")) :]
                    original_serialized = (
                        json.dumps(native, ensure_ascii=False, indent=2).replace("\n", newline) + trailing
                    )
                    if original_serialized != raw_text:
                        raise RuntimeError(f"f{fi} 源 JSON 无法按原换行格式无损重序列化，拒绝最小修复")
                    patched_text = json.dumps(patched, ensure_ascii=False, indent=2).replace("\n", newline) + trailing
                    dst_json.write_bytes(patched_text.encode("utf-8"))
                    repair_record.update(
                        {
                            "source_json": str(src_json),
                            "source_json_sha256": sha256_file(src_json),
                            "working_json": str(dst_json),
                            "working_json_sha256": sha256_file(dst_json),
                            "line_ending_preserved": newline == "\r\n",
                            "byte_size_before": len(raw_bytes),
                            "byte_size_after": dst_json.stat().st_size,
                        }
                    )
                    repair_records.append({"video_key": key, **repair_record})
                else:
                    dst_json.write_bytes(raw_bytes)
            else:
                dst_json.write_bytes(raw_bytes)
            if dst_json.read_bytes() != raw_bytes and repair_record is None:
                raise RuntimeError(f"f{fi} 非修复帧工作副本字节不一致")
            working_entries.append(
                {
                    "video_key": key,
                    "frame_index": fi,
                    "filename": filename,
                    "source_json": str(src_json),
                    "source_json_sha256": sha256_file(src_json),
                    "working_json": str(dst_json),
                    "working_json_sha256": sha256_file(dst_json),
                    "repaired": repair_record is not None,
                    "png_source_path": str(source_dir / filename),
                    "png_source_sha256": sha256_file(source_dir / filename)
                    if (source_dir / filename).is_file()
                    else None,
                }
            )
    # 复核源文件未被修改
    for entry in working_entries:
        if sha256_file(Path(entry["source_json"])) != entry["source_json_sha256"]:
            raise RuntimeError(f"源 JSON 被修改: {entry['source_json']}")
    manifest = {
        "schema_version": "1.0",
        "stage": "B1.9.1",
        "created_at_utc": utc_now(),
        "tool": "scripts/run_b19_1_final_propagation.py",
        "purpose": "独立修复工作副本（仅两处授权 bbox 右边界修复；不改源文件；不复制 PNG，候选/人工目录按需从源 PNG 复制）",
        "backup_manifest": str(backup_dir / "backup_manifest.json"),
        "backup_manifest_sha256": backup_manifest["manifest_sha256"],
        "counts": {"working_json_total": len(working_entries)},
        "repairs": repair_records,
        "frames": working_entries,
    }
    write_json_exclusive(working_copy_dir / "working_copy_manifest.json", manifest)
    # 检查是否出现新的越界（仅报告，不修复）
    new_oob = []
    for key, cfg in VIDEO_CONFIG.items():
        metadata = read_json(cfg["metadata"])
        width, height = int(metadata["width"]), int(metadata["height"])
        for p in sorted(cfg["working_dir"].glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            for si, shape in enumerate(data.get("shapes") or []):
                pts = shape.get("points") or []
                if not pts:
                    continue
                xs = [float(q[0]) for q in pts]
                ys = [float(q[1]) for q in pts]
                if min(xs) < 0 or min(ys) < 0 or max(xs) > width or max(ys) > height:
                    new_oob.append(
                        {
                            "video_key": key,
                            "frame_index": int(p.stem.rsplit("_", 1)[1]),
                            "shape_index": si,
                            "group_id": shape.get("group_id"),
                            "bbox": [min(xs), min(ys), max(xs), max(ys)],
                        }
                    )
    manifest["remaining_oob_after_authorized_repairs"] = new_oob
    write_json_exclusive(working_copy_dir / "working_copy_manifest_checked.json", manifest)
    return backup_manifest, manifest


def _load_raw_ai_boxes(
    key: str, expected_keyframes: Sequence[int], trial_manifest: dict[str, Any]
) -> dict[int, list[dict[str, Any]]]:
    raw: dict[int, list[dict[str, Any]]] = {}
    trial_dets: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for image in trial_manifest.get("images", []):
        k = str(image.get("video_key"))
        fi = int(image.get("frame_index"))
        dets = []
        for det in image.get("detections", []):
            if "bbox_xyxy" in det:
                dets.append({"bbox": [float(v) for v in det["bbox_xyxy"]], "score": det.get("score")})
        if dets:
            trial_dets[(k, fi)] = dets
    backup_video_dir = B16_BACKUP_DIR / key
    for fi in expected_keyframes:
        candidates = list(backup_video_dir.glob(f"*_{fi:06d}.json")) if backup_video_dir.is_dir() else []
        if candidates:
            data = json.loads(candidates[0].read_text(encoding="utf-8"))
            if data.get("checked") is False and all(
                shape.get("group_id") is None and not any(bool(v) for v in (shape.get("flags") or {}).values())
                for shape in data.get("shapes") or []
            ):
                raw[int(fi)] = [
                    {"bbox": _bbox(shape), "score": shape.get("score")} for shape in data.get("shapes") or []
                ]
                continue
        if (key, int(fi)) in trial_dets:
            raw[int(fi)] = trial_dets[(key, int(fi))]
    return raw


def _bbox(shape: dict[str, Any]) -> list[float]:
    pts = shape.get("points") or []
    xs = [float(p[0]) for p in pts]
    ys = [float(p[1]) for p in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def _generate_multiple_candidates(
    key: str,
    metadata: dict[str, Any],
    records: dict[int, dict[str, Any]],
    tracking,
    complete_keyframes: Sequence[int],
    output_dir: Path,
) -> dict[str, Any]:
    if output_dir.exists():
        raise RuntimeError(f"候选目录已存在，拒绝覆盖: {output_dir}")
    keyframes = sorted(int(fi) for fi in complete_keyframes)
    attr_records = {fi: frame_attr_record(records[fi]["data"]) for fi in keyframes}
    usable_anchors = [fi for fi in keyframes if frame_shape_attrs_complete(attr_records[fi])]
    anchor_records = {fi: attr_records[fi] for fi in usable_anchors}
    anchor_map = build_anchor_track_map(anchor_records, usable_anchors, tracking)
    pending = [fi for fi in sorted(records) if fi not in set(keyframes)]
    images_dir = output_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=False)
    frame_records: list[dict[str, Any]] = []
    risk_frames: list[dict[str, Any]] = []
    source_counts = {
        "group_id": {"human": 0, "ai_candidate": 0, "unfilled": 0},
        "visibility": {"human": 0, "ai_candidate": 0, "unfilled": 0},
        "occluded_by": {"human": 0, "ai_candidate": 0, "unfilled": 0},
        "occlusion_level": {"human": 0, "ai_candidate": 0, "unfilled": 0},
    }
    for fi in pending:
        rec = records[fi]
        data = rec["data"]
        shapes = data.get("shapes") or []
        boxes = [{"bbox": _bbox(shape), "score": shape.get("score")} for shape in shapes]
        prefilled = []
        for shape in shapes:
            gid = shape.get("group_id")
            prefilled.append(gid if isinstance(gid, int) and not isinstance(gid, bool) else None)
        propagated = propagate_frame_attributes(
            fi, boxes, tracking, anchor_map["track_to_group_id"], anchor_records, prefilled_gids=prefilled
        )
        merged, sources = merge_candidate_frame(data, propagated)
        src_png = Path(cfg_png_source(rec, key))
        dst_png = images_dir / rec["filename"]
        dst_json = images_dir / f"{Path(rec['filename']).stem}.json"
        shutil.copy2(src_png, dst_png)
        write_json_exclusive(dst_json, merged)
        # 风险检查（bbox/track/重叠/越界，不自动修改框）
        boxes_list = [bbox_of(shape) for shape in shapes]
        risk = assess_boxes_vs_tracking(
            fi, boxes_list, tracking, width=int(metadata["width"]), height=int(metadata["height"])
        )
        nearest = min(keyframes, key=lambda k: abs(k - fi)) if keyframes else None
        risk["nearest_keyframe"] = nearest
        risk["nearest_keyframe_gap_frames"] = None if nearest is None else abs(nearest - fi)
        risk["within_max_gap_35"] = (
            risk["nearest_keyframe_gap_frames"] is not None and risk["nearest_keyframe_gap_frames"] <= 35
        )
        risk_frames.append({"frame_index": fi, **risk})
        for shape_src in sources["shapes"]:
            for field in ("group_id", "visibility", "occluded_by"):
                source_counts[field][shape_src["sources"][field]] += 1
        source_counts["occlusion_level"][sources["frame"]["occlusion_level"]] += 1
        frame_records.append(
            {
                "frame_index": fi,
                "source_json": str(rec["json_path"]),
                "output_json": str(dst_json),
                "output_json_sha256": sha256_file(dst_json),
                "output_png_sha256": sha256_file(dst_png),
                "output_png_identical_to_source": sha256_file(dst_png) == sha256_file(src_png),
                "anchor_frame": propagated.get("anchor_frame"),
                "anchor_evidence": propagated.get("anchor_evidence"),
                "attribute_sources": sources,
            }
        )
    risk_frames.sort(key=lambda item: (-item["risk_score"], item["frame_index"]))
    checklist = {
        "video_key": key,
        "note": "风险排序为源 bbox 与 ByteTrack 检测匹配/重叠/越界/距关键帧启发式提示，仅用于优先人工复核，不自动增删改框。",
        "risk_frames": risk_frames,
    }
    write_json_exclusive(output_dir / "risk_checklist.json", checklist)
    manifest = {
        "schema_version": "1.0",
        "stage": "B1.9.1",
        "created_at_utc": utc_now(),
        "video_key": key,
        "not_ground_truth": True,
        "note": "AI 候选仅作待人工复核，不是已复核真值；全部 checked=false、review_status=pending；人工字段/bbox 原样保留。",
        "keyframes": keyframes,
        "candidate_frames": pending,
        "candidate_count": len(pending),
        "source_counts": source_counts,
        "anchor_map": {
            "track_to_group_id": anchor_map["track_to_group_id"],
            "anchor_frames_used": anchor_map["anchor_frames_used"],
            "conflicting_track_votes": anchor_map["conflicting_track_votes"],
            "unmatched_anchor_shapes": anchor_map["unmatched_anchor_shapes"],
        },
        "thresholds": {
            "max_gap_frames": 35,
            "min_box_iou": 0.5,
            "max_pair_overlap_diff": 0.35,
            "min_anchor_iou": 0.45,
            "min_track_iou": 0.45,
        },
        "frames": frame_records,
    }
    write_json_exclusive(output_dir / "propagation_manifest.json", manifest)
    return {
        "manifest": manifest,
        "manifest_sha256": sha256_file(output_dir / "propagation_manifest.json"),
        "checklist": checklist,
    }


def cfg_png_source(rec: dict[str, Any], key: str) -> str:
    # 工作副本只有 JSON；PNG 从源目录同名读取
    json_path = Path(rec["json_path"])
    source_png = PREANNOTATION_BATCH / key / "images" / rec["filename"]
    if source_png.is_file():
        return str(source_png)
    raise RuntimeError(f"缺少源 PNG: {source_png} ({json_path})")


def bbox_of(shape: dict[str, Any]) -> list[float]:
    return _bbox(shape)


def _conversion_compat_for_candidates(images_dir: Path, metadata_path: Path) -> dict[str, Any]:
    metadata = read_json(metadata_path)
    frame_metas = {int(item["frame_index"]): item for item in metadata["frames"]}
    per_frame_errors = []
    converted_frames = 0
    converted_objects = 0
    warnings: list[str] = []
    for p in sorted(images_dir.glob("*.json")):
        fi = int(p.stem.rsplit("_", 1)[1])
        data = json.loads(p.read_text(encoding="utf-8"))
        w: list[str] = []
        try:
            _frame, count = _convert_native_frame(
                data, metadata=metadata, frame_meta=frame_metas[fi], annotator="b19_1_candidate_compat", warnings=w
            )
            converted_frames += 1
            converted_objects += count
            warnings.extend(w)
        except ConversionError as exc:
            per_frame_errors.append({"frame_index": fi, "error": str(exc)})
    try:
        annotation, report = convert_native_annotations(
            images_dir, metadata_path, annotator="b19_1_candidate_compat", allow_missing_native=True
        )
        full = {"ok": True, "report": report, "annotation_frames": len(annotation.get("frames", []))}
    except ConversionError as exc:
        full = {"ok": False, "error": str(exc)}
    return {
        "per_frame": {
            "converted_frames": converted_frames,
            "converted_objects": converted_objects,
            "errors": per_frame_errors,
            "warning_count": len(warnings),
            "warning_samples": warnings[:8],
        },
        "full_converter_allow_missing_native": full,
    }


def _manual_partial_fallback(
    key: str,
    metadata: dict[str, Any],
    records: dict[int, dict[str, Any]],
    tracking,
    complete_keyframes: Sequence[int],
    output_dir: Path,
    strict_acceptance: dict[str, Any],
) -> dict[str, Any]:
    if output_dir.exists():
        raise RuntimeError(f"人工目录已存在，拒绝覆盖: {output_dir}")
    complete = set(int(fi) for fi in complete_keyframes)
    pending = [fi for fi in sorted(records) if fi not in complete]
    images_dir = output_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=False)
    frame_records: list[dict[str, Any]] = []
    for fi in pending:
        rec = records[fi]
        src_json = Path(rec["json_path"])
        # 工作副本 JSON 与源一致（f568 修复是完整关键帧，不在此 pending 集合；pending 均为未修复帧）
        raw_bytes = src_json.read_bytes()
        raw_text = raw_bytes.decode("utf-8")
        native = json.loads(raw_text)
        original_checked = native.get("checked")
        dst_json = images_dir / f"{Path(rec['filename']).stem}.json"
        if original_checked is not False:
            # 未完成图片保持待复核状态：仅将顶层 checked 置 false，保留全部人工字段/flags/bbox
            changed = json.loads(json.dumps(native))
            changed["checked"] = False
            diffs = _diff_paths(native, changed)
            if {p for p, _a, _b in diffs} != {"checked"}:
                raise RuntimeError(f"人工目录 f{fi} 仅允许调整 checked: {diffs}")
            newline = "\r\n" if "\r\n" in raw_text else "\n"
            trailing = raw_text[len(raw_text.rstrip("\r\n")) :]
            text = json.dumps(changed, ensure_ascii=False, indent=2).replace("\n", newline) + trailing
            dst_json.write_bytes(text.encode("utf-8"))
        else:
            dst_json.write_bytes(raw_bytes)
        src_png = PREANNOTATION_BATCH / key / "images" / rec["filename"]
        dst_png = images_dir / rec["filename"]
        shutil.copy2(src_png, dst_png)
        data = json.loads(dst_json.read_text(encoding="utf-8"))
        attr = frame_attr_record(data)
        boxes = [bbox_of(shape) for shape in data.get("shapes") or []]
        risk = assess_boxes_vs_tracking(
            fi, boxes, tracking, width=int(metadata["width"]), height=int(metadata["height"])
        )
        nearest = min(complete, key=lambda k: abs(k - fi)) if complete else None
        risk["nearest_keyframe"] = nearest
        risk["nearest_keyframe_gap_frames"] = None if nearest is None else abs(nearest - fi)
        risk["within_max_gap_35"] = (
            risk["nearest_keyframe_gap_frames"] is not None and risk["nearest_keyframe_gap_frames"] <= 35
        )
        # 仅记录异常 flags 结构（未填写是待标注常规状态，不列为结构异常）
        issues = []
        if len(attr["image_flag_active"]) > 1:
            issues.append(
                {"kind": "invalid_image_flag_count", "detail": f"Image Flags 多选: {attr['image_flag_active']}"}
            )
        for shape_info in attr["shapes"]:
            if not shape_info["flag_keys_valid"]:
                issues.append(
                    {
                        "kind": "invalid_shape_flag_keys",
                        "shape_index": shape_info["index"],
                        "group_id": shape_info["group_id"],
                    }
                )
            if not shape_info["visibility_valid"]:
                issues.append({"kind": "invalid_visibility_multiple", "shape_index": shape_info["index"]})
            if not shape_info["occluded_by_valid"]:
                issues.append({"kind": "invalid_occluded_by", "shape_index": shape_info["index"]})
        frame_records.append(
            {
                "frame_index": fi,
                "filename": rec["filename"],
                "state_in_working_copy": classify_state(data),
                "original_checked": original_checked,
                "manual_copy_checked": data.get("checked"),
                "only_checked_changed": original_checked is True,
                "source_json": str(PREANNOTATION_BATCH / key / "images" / f"{Path(rec['filename']).stem}.json"),
                "source_json_sha256": sha256_file(
                    PREANNOTATION_BATCH / key / "images" / f"{Path(rec['filename']).stem}.json"
                ),
                "output_json": str(dst_json),
                "output_json_sha256": sha256_file(dst_json),
                "output_png": str(dst_png),
                "output_png_sha256": sha256_file(dst_png),
                "shape_count": len(data.get("shapes") or []),
                "abnormal_flags_issues": issues,
                "risk": risk,
            }
        )
    frame_records.sort(key=lambda item: (-item["risk"]["risk_score"], item["frame_index"]))
    checklist = {
        "schema_version": "1.0",
        "stage": "B1.9.1",
        "video_key": key,
        "created_at_utc": utc_now(),
        "note": f"{key} 最终未生成 AI 候选；本目录为独立人工标注工作目录，仅复制尚未完整标注的原生 PNG/JSON，保留人工字段/bbox/异常 flags，不自动补造检测框或属性；所有未完成帧 checked=false、待人工复核。",
        "complete_human_keyframes": sorted(complete),
        "pending_frames_count": len(frame_records),
        "abnormal_flags_frames": [
            {"frame_index": item["frame_index"], "issues": item["abnormal_flags_issues"]}
            for item in frame_records
            if item["abnormal_flags_issues"]
        ],
        "strict_keyframe_acceptance": strict_acceptance,
        "frames_risk_order": frame_records,
    }
    write_json_exclusive(output_dir / "manual_checklist.json", checklist)
    return {"checklist": checklist, "manifest_sha256": sha256_file(output_dir / "manual_checklist.json")}


def classify_state(data: dict[str, Any]) -> str:
    from scripts.smart_attribute_preannotate import classify_frame_state

    return str(classify_frame_state(data)["state"])


def run_b19_1(*, backup_dir: Path = BACKUP_B19_1_DIR, analysis_dir: Path = ANALYSIS_DIR) -> dict[str, Any]:
    started = time.perf_counter()
    config = load_tracking_config(DEFAULT_CONFIG_PATH)
    verify_official_model(config, DEFAULT_CONFIG_PATH)
    if backup_dir.exists():
        raise RuntimeError(f"备份目录已存在: {backup_dir}")
    if analysis_dir.exists():
        raise RuntimeError(f"分析目录已存在: {analysis_dir}")
    if WORKING_COPY_DIR.exists():
        raise RuntimeError(f"工作副本目录已存在: {WORKING_COPY_DIR}")
    if CANDIDATE_MULTIPLE_DIR.exists():
        raise RuntimeError(f"候选目录已存在: {CANDIDATE_MULTIPLE_DIR}")
    if MANUAL_MULTIPLE_DIR.exists():
        raise RuntimeError(f"人工目录已存在: {MANUAL_MULTIPLE_DIR}")
    if MANUAL_PARTIAL_DIR.exists():
        raise RuntimeError(f"人工目录已存在: {MANUAL_PARTIAL_DIR}")
    protected_before = _protected_hashes()

    backup_manifest, working_manifest = prepare_backup_and_working_copy(backup_dir, WORKING_COPY_DIR)
    analysis_dir.mkdir(parents=True, exist_ok=False)
    trial_manifest = read_json(TRIAL_MANIFEST) if TRIAL_MANIFEST.is_file() else {}
    results: dict[str, Any] = {}
    timings: dict[str, Any] = {}

    for key, cfg in VIDEO_CONFIG.items():
        video_started = time.perf_counter()
        spec_audit = VideoSpec(key, cfg["metadata"], cfg["working_dir"], tuple(cfg["expected_keyframes"]))
        full_records_spec = VideoSpec(key, cfg["metadata"], cfg["working_dir"], tuple(cfg["expected_keyframes"]))
        metadata_loaded, records = load_video_records(full_records_spec)
        # 补齐 PNG 路径指向源目录（工作副本仅 JSON）
        for fi, rec in records.items():
            rec["png_path"] = PREANNOTATION_BATCH / key / "images" / rec["filename"]
            rec["png_exists"] = rec["png_path"].is_file()
        video_path = Path(metadata_loaded["video_path"])
        if not video_path.is_file():
            raise RuntimeError(f"视频不存在: {video_path}")
        tracking = track_full_video(key, video_path, config)
        tracking_elapsed = tracking.elapsed_seconds
        acceptance = strict_audit_keyframes(spec_audit, metadata_loaded, records, tracking)
        # 额外检查 optional keyframes（如 f20）实际状态
        optional_states = {}
        for fi in cfg["optional_keyframes"]:
            rec = records.get(int(fi))
            if rec is None:
                optional_states[str(fi)] = "missing"
            else:
                optional_states[str(fi)] = rec["state"]
        complete_keyframes = sorted(int(fi) for fi in acceptance["reviewed_keyframes"])
        validation_spec = VideoSpec(key, cfg["metadata"], cfg["working_dir"], tuple(complete_keyframes))
        validation = run_leave_one_keyframe_out_validation(validation_spec, metadata_loaded, records, tracking)
        raw_ai = _load_raw_ai_boxes(key, complete_keyframes, trial_manifest)
        ai_diff = raw_ai_box_diff(validation_spec, metadata_loaded, records, tracking, raw_ai)
        pending_risk = assess_pending_frames(
            validation_spec, metadata_loaded, records, tracking, keyframe_indices=complete_keyframes
        )
        gate = evaluate_candidate_gate(acceptance, validation)
        write_json_exclusive(
            analysis_dir / f"keyframe_acceptance_{key}.json",
            {**acceptance, "optional_keyframe_states": optional_states},
        )
        write_json_exclusive(analysis_dir / f"validation_{key}.json", validation)
        write_json_exclusive(analysis_dir / f"ai_vs_human_bbox_{key}.json", ai_diff)
        write_json_exclusive(analysis_dir / f"pending_risk_{key}.json", pending_risk)
        decision: dict[str, Any] = {
            "keyframe_acceptance_accepted": acceptance["accepted"],
            "keyframe_acceptance_reasons": acceptance["blocking_reasons"],
            "optional_keyframe_states": optional_states,
            "complete_reviewed_keyframes": complete_keyframes,
            "validation_gate": gate,
        }
        if key == "Multiple_cats":
            if acceptance["accepted"] and gate["passed"]:
                gen = _generate_multiple_candidates(
                    key, metadata_loaded, records, tracking, complete_keyframes, CANDIDATE_MULTIPLE_DIR
                )
                compat = _conversion_compat_for_candidates(CANDIDATE_MULTIPLE_DIR / "images", cfg["metadata"])
                write_json_exclusive(analysis_dir / "candidate_converter_compatibility.json", compat)
                decision.update(
                    {
                        "final_action": "generate_candidates",
                        "candidate_dir": str(CANDIDATE_MULTIPLE_DIR),
                        "candidate_count": gen["manifest"]["candidate_count"],
                        "candidate_manifest_sha256": gen["manifest_sha256"],
                        "converter_compatibility": compat,
                    }
                )
            else:
                # 关键帧验收通过但传播验证未达事先门槛：不生成 AI 候选；为让用户直接进入最终人工复核，
                # 生成独立人工标注工作目录（仅复制未完整帧，不自动补属性/不造框）。
                manual = _manual_partial_fallback(
                    key, metadata_loaded, records, tracking, complete_keyframes, MANUAL_MULTIPLE_DIR, acceptance
                )
                decision.update(
                    {
                        "final_action": "manual_review_directory_gate_failed",
                        "reasons": gate["reasons"],
                        "manual_dir": str(MANUAL_MULTIPLE_DIR),
                        "manual_pending_count": manual["checklist"]["pending_frames_count"],
                        "manual_checklist_sha256": manual["manifest_sha256"],
                    }
                )
        else:  # partially_blocked
            if acceptance["accepted"] and gate["passed"]:
                raise RuntimeError(
                    "partially_blocked 意外通过门槛；本阶段脚本按最新数据预期走人工目录分支，请人工复核后扩展"
                )
            manual = _manual_partial_fallback(
                key, metadata_loaded, records, tracking, complete_keyframes, MANUAL_PARTIAL_DIR, acceptance
            )
            decision.update(
                {
                    "final_action": "manual_review_directory",
                    "manual_dir": str(MANUAL_PARTIAL_DIR),
                    "manual_pending_count": manual["checklist"]["pending_frames_count"],
                    "manual_checklist_sha256": manual["manifest_sha256"],
                    "reason": "关键帧严格验收未通过/独立验证效果不足，停止属性传播，转为人工标注工作目录。",
                }
            )
        timings[key] = {
            "tracking_elapsed_seconds": round(tracking_elapsed, 3),
            "total_elapsed_seconds": round(time.perf_counter() - video_started, 3),
            "frame_count": tracking.frame_count,
            "track_ids": list(tracking.track_ids),
        }
        results[key] = {
            "video": metadata_loaded.get("video"),
            "width": metadata_loaded["width"],
            "height": metadata_loaded["height"],
            "candidate_frames_total": len(records),
            "expected_keyframes": list(cfg["expected_keyframes"]),
            "keyframe_state_counts": acceptance["state_counts"],
            "keyframe_missing_fields_count": acceptance["missing_fields_count"],
            "keyframe_image_flag_missing_or_invalid_frames": acceptance.get("image_flag_missing_or_invalid_frames"),
            "keyframe_bbox_oob_count": acceptance["bbox_oob_count"],
            "keyframe_hard_issue_count": acceptance["hard_issue_count"],
            "identity_consistency": acceptance["identity_consistency"],
            "pending": {
                k: pending_risk[k]
                for k in (
                    "pending_frames_count",
                    "total_shapes",
                    "total_fields",
                    "human_filled_fields",
                    "missing_fields",
                    "missing_image_flags",
                    "auto_filled_fields",
                    "suspected_bbox_review_frames_count",
                    "suspected_bbox_review_frames",
                    "pending_frames",
                )
            },
            "decision": decision,
            "validation_files": {
                "acceptance": str(analysis_dir / f"keyframe_acceptance_{key}.json"),
                "validation": str(analysis_dir / f"validation_{key}.json"),
                "ai_diff": str(analysis_dir / f"ai_vs_human_bbox_{key}.json"),
                "pending_risk": str(analysis_dir / f"pending_risk_{key}.json"),
            },
        }
    protected_after = _protected_hashes()
    if protected_before != protected_after:
        raise RuntimeError("受保护文件哈希在运行期间发生变化")
    manifest = {
        "schema_version": "1.0",
        "stage": "B1.9.1",
        "created_at_utc": utc_now(),
        "tool": "scripts/run_b19_1_final_propagation.py",
        "not_ground_truth": True,
        "backup": {
            "backup_dir": str(backup_dir),
            "backup_manifest": str(backup_dir / "backup_manifest.json"),
            "backup_manifest_sha256": backup_manifest["manifest_sha256"],
            "counts": backup_manifest["counts"],
        },
        "working_copy": {
            "dir": str(WORKING_COPY_DIR),
            "manifest": str(WORKING_COPY_DIR / "working_copy_manifest_checked.json"),
            "manifest_sha256": sha256_file(WORKING_COPY_DIR / "working_copy_manifest_checked.json"),
            "repairs": working_manifest["repairs"],
            "remaining_oob_after_authorized_repairs": working_manifest.get("remaining_oob_after_authorized_repairs"),
        },
        "model": {
            "weights_sha256": sha256_file(Path(config.model_path)),
            "tracking_config_sha256": sha256_file(DEFAULT_CONFIG_PATH),
            "conf": config.conf,
            "iou": config.iou,
            "imgsz": config.imgsz,
            "classes": list(config.classes),
            "tracker": config.tracker,
        },
        "protected_hashes_before": protected_before,
        "protected_hashes_after": protected_after,
        "protected_unchanged": True,
        "timings": timings,
        "videos": results,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    write_json_exclusive(analysis_dir / "run_manifest.json", manifest)
    manifest["run_manifest_sha256"] = sha256_file(analysis_dir / "run_manifest.json")
    return manifest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage B1.9.1 关键帧重新验收与最终属性传播")
    parser.add_argument("--backup-dir", default=str(BACKUP_B19_1_DIR))
    parser.add_argument("--analysis-dir", default=str(ANALYSIS_DIR))
    args = parser.parse_args(argv)
    try:
        summary = run_b19_1(backup_dir=Path(args.backup_dir), analysis_dir=Path(args.analysis_dir))
    except Exception as exc:  # noqa: BLE001
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    compact = {
        "stage": summary["stage"],
        "elapsed_seconds": summary["elapsed_seconds"],
        "backup_manifest": summary["backup"]["backup_manifest"],
        "backup_manifest_sha256": summary["backup"]["backup_manifest_sha256"],
        "analysis_manifest": str(Path(args.analysis_dir) / "run_manifest.json"),
        "analysis_manifest_sha256": summary.get("run_manifest_sha256"),
        "working_copy_repairs": summary["working_copy"]["repairs"],
        "protected_unchanged": summary["protected_unchanged"],
        "videos": {
            key: {
                "keyframe_acceptance_accepted": data["decision"]["keyframe_acceptance_accepted"],
                "keyframe_acceptance_reasons": data["decision"]["keyframe_acceptance_reasons"],
                "optional_keyframe_states": data["decision"]["optional_keyframe_states"],
                "complete_reviewed_keyframes": data["decision"]["complete_reviewed_keyframes"],
                "validation_comparison": data["decision"]["validation_gate"]["comparison"],
                "final_action": data["decision"]["final_action"],
                "candidate_count": data["decision"].get("candidate_count"),
                "manual_pending_count": data["decision"].get("manual_pending_count"),
                "pending": {
                    k: data["pending"][k]
                    for k in (
                        "pending_frames_count",
                        "total_fields",
                        "auto_filled_fields",
                        "suspected_bbox_review_frames_count",
                    )
                },
            }
            for key, data in summary["videos"].items()
        },
    }
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
