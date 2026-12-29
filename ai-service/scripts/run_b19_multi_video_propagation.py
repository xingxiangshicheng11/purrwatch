"""Stage B1.9：多猫视频智能属性传播运行入口（备份 -> 关键帧严格验收 -> 独立留出验证 -> 候选门槛）。

本入口只做只读分析/受保护输出：
- 不修改源 preannotation_batch；
- 不修改 Eating 最终验收目录；
- 关键帧严格验收未通过时暂停该视频候选生成（不创建/不写入候选目录）；
- 仅在视频通过关键帧验收且独立验证达到门槛时，才在独立候选目录生成待复核 JSON。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Sequence

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from app.tracking_main import DEFAULT_CONFIG_PATH, load_tracking_config  # noqa: E402
from scripts.eating_b17_acceptance import sha256_file  # noqa: E402
from scripts.multi_video_attribute_propagation import (  # noqa: E402
    VideoSpec,
    assess_pending_frames,
    copy_backup_native_json,
    evaluate_candidate_gate,
    frame_attr_record,
    frame_shape_attrs_complete,
    load_video_records,
    propagate_frame_attributes,
    raw_ai_box_diff,
    run_leave_one_keyframe_out_validation,
    strict_audit_keyframes,
    utc_now,
    write_json_exclusive,
)
from scripts.preannotate_occlusion_frames import verify_official_model  # noqa: E402
from scripts.smart_attribute_preannotate import track_full_video  # noqa: E402

AI_OUTPUTS = AI_SERVICE_ROOT / "outputs"
PREANNOTATION_BATCH = AI_OUTPUTS / "preannotation_batch"
BACKUP_B19_DIR = AI_OUTPUTS / "preannotation_batch_backup_b19"
ANALYSIS_DIR = AI_OUTPUTS / "b19_multi_video_propagation"
DEFAULT_TRIAL_MANIFEST = AI_OUTPUTS / "preannotation_trial" / "preannotation_manifest.json"
B16_BACKUP_DIR = AI_OUTPUTS / "preannotation_batch_backup_b16"
EATING_FINAL_DIR = AI_OUTPUTS / "eating_reviewed_b17_2"

VIDEO_SPECS: tuple[VideoSpec, ...] = (
    VideoSpec(
        key="Multiple_cats",
        metadata_path=AI_OUTPUTS / "occlusion_study" / "metadata" / "Multiple_cats.json",
        source_dir=PREANNOTATION_BATCH / "Multiple_cats" / "images",
        expected_keyframes=(88, 122, 173, 209, 245, 254),
    ),
    VideoSpec(
        key="partially_blocked",
        metadata_path=AI_OUTPUTS / "occlusion_study" / "metadata" / "partially_blocked.json",
        source_dir=PREANNOTATION_BATCH / "partially_blocked" / "images",
        expected_keyframes=(17, 19, 55, 141, 146, 285, 386, 485, 568, 662),
    ),
)
CANDIDATE_DIRS = {
    "Multiple_cats": AI_OUTPUTS / "propagation_multiple_cats_b19",
    "partially_blocked": AI_OUTPUTS / "propagation_partially_blocked_b19",
}


def _load_raw_ai_boxes(spec: VideoSpec, trial_manifest: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    """从 B1.6 备份（未标注原始 AI 占位）与 B1.3 trial manifest 收集原始 AI bbox。"""
    raw: dict[int, list[dict[str, Any]]] = {}
    trial_dets: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for image in trial_manifest.get("images", []):
        key = str(image.get("video_key"))
        fi = int(image.get("frame_index"))
        dets = []
        for det in image.get("detections", []):
            if "bbox_xyxy" in det:
                dets.append({"bbox": [float(v) for v in det["bbox_xyxy"]], "score": det.get("score")})
        if dets:
            trial_dets[(key, fi)] = dets
    backup_video_dir = B16_BACKUP_DIR / spec.key
    for fi in spec.expected_keyframes:
        candidates = list(backup_video_dir.glob(f"*_{fi:06d}.json")) if backup_video_dir.is_dir() else []
        if candidates:
            data = json.loads(candidates[0].read_text(encoding="utf-8"))
            # 只接受原始 AI 占位（所有 shape 尚未人工填写）；已复核的旧人工帧不当作 AI bbox
            if data.get("checked") is False and all(
                shape.get("group_id") is None and not any(bool(v) for v in (shape.get("flags") or {}).values())
                for shape in data.get("shapes") or []
            ):
                raw[int(fi)] = [
                    {"bbox": [float(v) for v in _bbox(shape)], "score": shape.get("score")}
                    for shape in data.get("shapes") or []
                ]
                continue
        if (spec.key, int(fi)) in trial_dets:
            raw[int(fi)] = trial_dets[(spec.key, int(fi))]
    return raw


def _bbox(shape: dict[str, Any]) -> list[float]:
    points = shape.get("points") or []
    xs = [float(point[0]) for point in points]
    ys = [float(point[1]) for point in points]
    return [min(xs), min(ys), max(xs), max(ys)]


def _protected_hashes() -> dict[str, str | None]:
    paths = {
        "weights": Path(
            os.environ.get(
                "PURRWATCH_DESKTOP_WEIGHTS",
                str(Path(__file__).resolve().parents[1] / "weights" / "yolo26n_cat.pt"),
            )
        ),
        "tracking_config": DEFAULT_CONFIG_PATH,
        "eating_final_merge_manifest": EATING_FINAL_DIR / "merge_manifest.json",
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
    }
    return {key: sha256_file(path) if path.is_file() else None for key, path in paths.items()}


def _generate_candidates_for_video(
    spec: VideoSpec,
    metadata: dict[str, Any],
    records: dict[int, dict[str, Any]],
    tracking,
    keyframe_indices: Sequence[int],
    candidate_dir: Path,
) -> dict[str, Any]:
    """仅在门槛通过时调用：生成独立候选目录（保护人工字段；仅补缺失；不增删框）。"""
    if candidate_dir.exists():
        raise RuntimeError(f"候选输出目录已存在，拒绝覆盖: {candidate_dir}")
    keyframes = sorted(int(fi) for fi in keyframe_indices)
    attr_records = {fi: frame_attr_record(records[fi]["data"]) for fi in keyframes}
    usable_anchors = [fi for fi in keyframes if frame_shape_attrs_complete(attr_records[fi])]
    anchor_records = {fi: attr_records[fi] for fi in usable_anchors}
    from scripts.multi_video_attribute_propagation import build_anchor_track_map, merge_candidate_frame

    anchor_map = build_anchor_track_map(anchor_records, usable_anchors, tracking)
    pending = [fi for fi in sorted(records) if fi not in set(keyframes)]
    images_dir = candidate_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=False)
    frame_records: list[dict[str, Any]] = []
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
            fi,
            boxes,
            tracking,
            anchor_map["track_to_group_id"],
            anchor_records,
            prefilled_gids=prefilled,
        )
        merged, sources = merge_candidate_frame(data, propagated)
        import shutil

        dst_png = images_dir / rec["filename"]
        dst_json = images_dir / f"{Path(rec['filename']).stem}.json"
        shutil.copy2(rec["png_path"], dst_png)
        write_json_exclusive(dst_json, merged)
        frame_records.append(
            {
                "frame_index": fi,
                "source_json": str(rec["json_path"]),
                "output_json": str(dst_json),
                "output_json_sha256": sha256_file(dst_json),
                "output_png_sha256": sha256_file(dst_png),
                "anchor_frame": propagated.get("anchor_frame"),
                "anchor_evidence": propagated.get("anchor_evidence"),
                "attribute_sources": sources,
            }
        )
    manifest = {
        "schema_version": "1.0",
        "stage": "B1.9",
        "created_at_utc": utc_now(),
        "video_key": spec.key,
        "not_ground_truth": True,
        "note": "AI 候选仅作待人工复核，不是已复核真值；全部 checked=false、review_status=pending。",
        "keyframes": keyframes,
        "candidate_frames": pending,
        "anchor_map": {
            "track_to_group_id": anchor_map["track_to_group_id"],
            "anchor_frames_used": anchor_map["anchor_frames_used"],
            "conflicting_track_votes": anchor_map["conflicting_track_votes"],
            "unmatched_anchor_shapes": anchor_map["unmatched_anchor_shapes"],
        },
        "frames": frame_records,
    }
    write_json_exclusive(candidate_dir / "propagation_manifest.json", manifest)
    return manifest


def run_b19(
    *,
    backup_dir: Path = BACKUP_B19_DIR,
    analysis_dir: Path = ANALYSIS_DIR,
) -> dict[str, Any]:
    started = time.perf_counter()
    config = load_tracking_config(DEFAULT_CONFIG_PATH)
    verify_official_model(config, DEFAULT_CONFIG_PATH)
    if backup_dir.exists():
        raise RuntimeError(f"备份目录已存在，拒绝覆盖: {backup_dir}")
    if analysis_dir.exists():
        raise RuntimeError(f"分析输出目录已存在，拒绝覆盖: {analysis_dir}")
    for path in CANDIDATE_DIRS.values():
        if path.exists():
            raise RuntimeError(f"候选输出目录已存在，拒绝覆盖: {path}")
    protected_before = _protected_hashes()
    trial_manifest = (
        json.loads(DEFAULT_TRIAL_MANIFEST.read_text(encoding="utf-8")) if DEFAULT_TRIAL_MANIFEST.is_file() else {}
    )

    # 1) 备份全部最新原生 JSON（先备份，再分析）
    backup_manifest = copy_backup_native_json(PREANNOTATION_BATCH, backup_dir, expected_total=143)
    backup_manifest_sha = backup_manifest["manifest_sha256"]

    analysis_dir.mkdir(parents=True, exist_ok=False)
    results: dict[str, Any] = {}
    timings: dict[str, Any] = {}
    for spec in VIDEO_SPECS:
        video_started = time.perf_counter()
        metadata, records = load_video_records(spec)
        video_path = Path(metadata["video_path"])
        if not video_path.is_file():
            raise RuntimeError(f"视频不存在: {video_path}")
        tracking = track_full_video(spec.key, video_path, config)
        tracking_elapsed = tracking.elapsed_seconds
        acceptance = strict_audit_keyframes(spec, metadata, records, tracking)
        validation = run_leave_one_keyframe_out_validation(spec, metadata, records, tracking)
        raw_ai = _load_raw_ai_boxes(spec, trial_manifest)
        ai_diff = raw_ai_box_diff(spec, metadata, records, tracking, raw_ai)
        pending_risk = assess_pending_frames(
            spec, metadata, records, tracking, keyframe_indices=spec.expected_keyframes
        )
        gate = evaluate_candidate_gate(acceptance, validation)
        candidate_dir = CANDIDATE_DIRS[spec.key]
        # 关键帧严格验收未通过 -> 暂停传播，不创建候选目录、不写候选结果
        candidates_generated = False
        candidate_generation_skipped_reason = None
        if not acceptance["accepted"]:
            candidate_generation_skipped_reason = "关键帧严格验收未通过，暂停该视频传播: " + "；".join(
                acceptance["blocking_reasons"]
            )
        elif not gate["passed"]:
            candidate_generation_skipped_reason = "独立留出验证未达到候选生成门槛: " + "；".join(gate["reasons"])
        else:
            # 当前数据未走到这里；保留受控生成入口
            results[f"{spec.key}_candidate_manifest"] = _generate_candidates_for_video(
                spec, metadata, records, tracking, spec.expected_keyframes, candidate_dir
            )
            candidates_generated = True
        write_json_exclusive(analysis_dir / f"validation_{spec.key}.json", validation)
        write_json_exclusive(analysis_dir / f"keyframe_acceptance_{spec.key}.json", acceptance)
        write_json_exclusive(analysis_dir / f"pending_risk_{spec.key}.json", pending_risk)
        write_json_exclusive(analysis_dir / f"ai_vs_human_bbox_{spec.key}.json", ai_diff)
        timings[spec.key] = {
            "tracking_elapsed_seconds": round(tracking_elapsed, 3),
            "total_elapsed_seconds": round(time.perf_counter() - video_started, 3),
            "frame_count": tracking.frame_count,
            "track_ids": list(tracking.track_ids),
        }
        results[spec.key] = {
            "video": metadata.get("video"),
            "video_path": str(video_path),
            "width": metadata["width"],
            "height": metadata["height"],
            "fps": metadata["fps"],
            "total_video_frames": metadata.get("total_frames"),
            "candidate_frames_total": len(records),
            "expected_keyframes": list(spec.expected_keyframes),
            "keyframe_acceptance_accepted": acceptance["accepted"],
            "keyframe_acceptance_reasons": acceptance["blocking_reasons"],
            "keyframe_state_counts": acceptance["state_counts"],
            "keyframe_missing_fields_count": acceptance["missing_fields_count"],
            "keyframe_bbox_oob_count": acceptance["bbox_oob_count"],
            "keyframe_hard_issue_count": acceptance["hard_issue_count"],
            "identity_consistency": acceptance["identity_consistency"],
            "validation_b16_generalized": validation["b16_generalized"],
            "validation_b15_same_conditions": validation["b15_same_conditions"],
            "validation_comparison": validation["comparison"],
            "ai_box_diff_totals": ai_diff["totals"],
            "ai_box_unavailable_frames": ai_diff["raw_ai_unavailable_frames"],
            "pending": {
                key: pending_risk[key]
                for key in (
                    "pending_frames_count",
                    "total_shapes",
                    "total_fields",
                    "human_filled_fields",
                    "missing_fields",
                    "missing_image_flags",
                    "auto_filled_fields",
                    "suspected_bbox_review_frames_count",
                    "suspected_bbox_review_frames",
                )
            },
            "candidate_gate": gate,
            "candidates_generated": candidates_generated,
            "candidate_output_dir": str(candidate_dir) if candidates_generated else None,
            "candidate_generation_skipped_reason": candidate_generation_skipped_reason,
            "validation_file": str(analysis_dir / f"validation_{spec.key}.json"),
            "acceptance_file": str(analysis_dir / f"keyframe_acceptance_{spec.key}.json"),
            "pending_risk_file": str(analysis_dir / f"pending_risk_{spec.key}.json"),
            "ai_diff_file": str(analysis_dir / f"ai_vs_human_bbox_{spec.key}.json"),
        }
    protected_after = _protected_hashes()
    protected_unchanged = protected_before == protected_after
    if not protected_unchanged:
        raise RuntimeError("受保护文件哈希在运行期间发生变化，拒绝生成最终 manifest")
    summary = {
        "schema_version": "1.0",
        "stage": "B1.9",
        "created_at_utc": utc_now(),
        "tool": "scripts/run_b19_multi_video_propagation.py",
        "not_ground_truth": True,
        "backup": {
            "backup_dir": str(backup_dir),
            "backup_manifest": str(backup_dir / "backup_manifest.json"),
            "backup_manifest_sha256": backup_manifest_sha,
            "counts": backup_manifest["counts"],
        },
        "algorithm": {
            "reused": [
                "YOLO26n 正式 best.pt + 正式 tracking.yaml（conf=0.35/iou=0.7/imgsz=640/classes=[0]/bytetrack.yaml）",
                "ByteTrack 全视频连续跟踪（scripts.smart_attribute_preannotate.track_full_video）",
                "B1.6 属性传播逻辑的泛化可复用模块 scripts/multi_video_attribute_propagation.py",
                "B1.5 predict_frame_attributes 作为同条件对比基线",
                "B1.7.2 严格原生审计口径",
            ],
            "thresholds": {
                "max_gap_frames": 35,
                "min_box_iou": 0.50,
                "max_pair_overlap_diff": 0.35,
                "min_anchor_iou": 0.45,
                "min_track_iou": 0.45,
            },
            "conservative_guards": [
                "不固定每帧猫数",
                "目标帧全部 shape 需有已知 Group ID 才传播属性/Image Flag",
                "锚点 Group ID 集合/数量必须与目标一致，否则拒绝传播",
                "occluded_by 引用必须存在于目标身份集合、禁止自指/悬空",
                "不根据 bbox 重叠直接推断遮挡关系",
                "身份冲突/不可靠保持未填写，不凭空生成 bbox",
            ],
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
        "protected_unchanged": protected_unchanged,
        "candidate_dirs": {key: str(path) for key, path in CANDIDATE_DIRS.items()},
        "candidate_dirs_created": {key: path.exists() for key, path in CANDIDATE_DIRS.items()},
        "timings": timings,
        "videos": results,
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    write_json_exclusive(analysis_dir / "run_manifest.json", summary)
    summary["run_manifest_sha256"] = sha256_file(analysis_dir / "run_manifest.json")
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage B1.9 多猫视频智能属性传播（验收/验证/受控候选）")
    parser.add_argument("--backup-dir", default=str(BACKUP_B19_DIR))
    parser.add_argument("--analysis-dir", default=str(ANALYSIS_DIR))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        summary = run_b19(backup_dir=Path(args.backup_dir), analysis_dir=Path(args.analysis_dir))
    except Exception as exc:  # noqa: BLE001 - CLI 明确输出错误
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    compact = {
        "stage": summary["stage"],
        "elapsed_seconds": summary["elapsed_seconds"],
        "backup_manifest": summary["backup"]["backup_manifest"],
        "backup_manifest_sha256": summary["backup"]["backup_manifest_sha256"],
        "analysis_manifest": str(Path(args.analysis_dir) / "run_manifest.json"),
        "analysis_manifest_sha256": summary.get("run_manifest_sha256"),
        "protected_unchanged": summary["protected_unchanged"],
        "candidate_dirs_created": summary["candidate_dirs_created"],
        "videos": {
            key: {
                "keyframe_acceptance_accepted": data["keyframe_acceptance_accepted"],
                "keyframe_acceptance_reasons": data["keyframe_acceptance_reasons"],
                "validation_comparison": data["validation_comparison"],
                "candidates_generated": data["candidates_generated"],
                "candidate_generation_skipped_reason": data["candidate_generation_skipped_reason"],
                "pending": data["pending"],
            }
            for key, data in summary["videos"].items()
        },
    }
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
