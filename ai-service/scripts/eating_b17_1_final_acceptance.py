"""Stage B1.7.1：Eating 最终修复（仅授权两处 bbox 右边界）与重新验收。

严格约束：
- 先备份最新 48 份人工标注（原 26 + 最新 22）到独立目录并记录 SHA256；
- 在新的独立合并目录 `outputs/eating_reviewed_b17_1/images/` 中仅修复授权两处：
    f149 shapes[1] (group_id=2) 的 points[1][0]、points[2][0]：2560.2307692307695 -> 2560.0
    f203 shapes[1] (group_id=2) 的 points[1][0]、points[2][0]：2560.2307692307695 -> 2560.0
- 不修改源目录、不修改其他坐标及人工属性；
- 重新审计最新 48 帧原生字段完整性（不将缺失字段自动视为人工确认，不自动标记复核）；
- 核对 B1.7 之前缺失的 16 项字段是否补齐；
- 更新 B1.6 辅助效果统计；
- 不启动 B2，不修改权重/配置/模板/其他视频。
"""

from __future__ import annotations

import argparse
import copy
import json
import shutil
import sys
from collections import Counter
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
from scripts.eating_b17_acceptance import (  # noqa: E402
    B16_BACKUP_MANIFEST_PATH,
    B16_EATING_DIR,
    B16_MANIFEST_PATH,
    CAT_TOKEN_RE,
    EXPECTED_TOTAL_FRAMES,
    METADATA_PATH,
    SOURCE_EATING_DIR,
    AcceptanceError,
    _aggregate_audits,
    _ensure_new_dir,
    _frame_filename,
    _occluded_by_value,
    _read_json,
    _write_json_exclusive,
    audit_native_frame,
    compute_b16_effect_stats,
    compute_cross_frame_hints,
    scan_directory_states,
    sha256_file,
    verify_source_batch_against_b16_backup,
)
from scripts.smart_attribute_preannotate import classify_frame_state  # noqa: E402

DEFAULT_BACKUP_DIR = AI_SERVICE_ROOT / "outputs" / "eating_reviewed_b17_1_backup"
DEFAULT_OUTPUT_DIR = AI_SERVICE_ROOT / "outputs" / "eating_reviewed_b17_1"
B17_ACCEPTANCE_AUDIT_PATH = AI_SERVICE_ROOT / "outputs" / "eating_reviewed_b17" / "acceptance_audit.json"
B17_BACKUP_MANIFEST_PATH = AI_SERVICE_ROOT / "outputs" / "eating_reviewed_b17_backup" / "backup_manifest.json"

AUTHORIZED_REPAIRS: dict[int, dict[str, Any]] = {
    149: {
        "frame_index": 149,
        "shape_index": 1,
        "group_id": 2,
        "point_indices": [1, 2],
        "x_before": 2560.2307692307695,
        "x_after": 2560.0,
    },
    203: {
        "frame_index": 203,
        "shape_index": 1,
        "group_id": 2,
        "point_indices": [1, 2],
        "x_before": 2560.2307692307695,
        "x_after": 2560.0,
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _occ_tokens_valid(tokens: Sequence[str]) -> bool:
    """校验 occluded_by 已填 tokens 是否合法（none/unknown 只能单独使用；多来源仅允许 cat_XX/other）。"""
    if not tokens:
        return False
    if len(tokens) == 1:
        token = tokens[0]
        return token in {"none", "unknown", "other"} or bool(CAT_TOKEN_RE.fullmatch(token))
    if "none" in tokens or "unknown" in tokens:
        return False
    return all(token == "other" or bool(CAT_TOKEN_RE.fullmatch(token)) for token in tokens)


def _diff_paths(a: Any, b: Any, prefix: str = "") -> list[tuple[str, Any, Any]]:
    """递归列出两个 JSON 值的差异路径。"""
    diffs: list[tuple[str, Any, Any]] = []
    if type(a) is not type(b):
        return [(prefix or "$", a, b)]
    if isinstance(a, dict):
        for key in sorted(set(a) | set(b)):
            path = f"{prefix}.{key}" if prefix else str(key)
            if key not in a:
                diffs.append((path, "<missing>", b[key]))
            elif key not in b:
                diffs.append((path, a[key], "<missing>"))
            else:
                diffs.extend(_diff_paths(a[key], b[key], path))
    elif isinstance(a, list):
        if len(a) != len(b):
            diffs.append((prefix or "$", len(a), len(b)))
        else:
            for index, (left, right) in enumerate(zip(a, b)):
                diffs.extend(_diff_paths(left, right, f"{prefix}[{index}]"))
    elif a != b:
        diffs.append((prefix or "$", a, b))
    return diffs


def apply_authorized_repair(
    native: dict[str, Any],
    frame_index: int,
    *,
    repairs: dict[int, dict[str, Any]] = AUTHORIZED_REPAIRS,
) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """仅对白名单帧/形状应用授权修复；其他差异一律视为失败。"""
    spec = repairs.get(frame_index)
    if spec is None:
        return copy.deepcopy(native), None
    patched = copy.deepcopy(native)
    shape_index = int(spec["shape_index"])
    shapes = patched.get("shapes")
    if not isinstance(shapes, list) or shape_index >= len(shapes):
        raise AcceptanceError(f"f{frame_index} 授权修复失败：shapes[{shape_index}] 不存在")
    shape = shapes[shape_index]
    if shape.get("group_id") != spec["group_id"]:
        raise AcceptanceError(
            f"f{frame_index} shapes[{shape_index}] group_id={shape.get('group_id')!r} != 授权 {spec['group_id']}"
        )
    if shape.get("shape_type") != "rectangle":
        raise AcceptanceError(f"f{frame_index} shapes[{shape_index}] shape_type 非 rectangle")
    points = shape.get("points")
    if not isinstance(points, list) or len(points) != 4:
        raise AcceptanceError(f"f{frame_index} shapes[{shape_index}] points 非 4 点矩形")
    changes: list[dict[str, Any]] = []
    for point_index in spec["point_indices"]:
        point = points[point_index]
        if not isinstance(point, list) or len(point) != 2:
            raise AcceptanceError(f"f{frame_index} shapes[{shape_index}].points[{point_index}] 非法")
        if abs(float(point[0]) - float(spec["x_before"])) > 1e-9:
            raise AcceptanceError(
                f"f{frame_index} shapes[{shape_index}].points[{point_index}][0]={point[0]!r} 与授权前值 "
                f"{spec['x_before']} 不一致，拒绝修复"
            )
        before = list(point)
        point[0] = float(spec["x_after"])
        changes.append(
            {
                "point_index": point_index,
                "before": before,
                "after": list(point),
            }
        )
    diffs = _diff_paths(native, patched)
    expected_paths = {f"shapes[{shape_index}].points[{point_index}][0]" for point_index in spec["point_indices"]}
    actual_paths = {path for path, _old, _new in diffs}
    if actual_paths != expected_paths:
        raise AcceptanceError(f"f{frame_index} 授权修复产生非预期差异: {[path for path, _a, _b in diffs]}")
    record = {
        "frame_index": frame_index,
        "shape_index": shape_index,
        "group_id": spec["group_id"],
        "authorized_x_before": spec["x_before"],
        "authorized_x_after": spec["x_after"],
        "changed_points": changes,
        "changed_json_paths": sorted(actual_paths),
        "only_authorized_fields_changed": True,
    }
    return patched, record


def prepare_b171(
    *,
    source_dir: Path,
    b16_dir: Path,
    metadata_path: Path,
    b16_manifest_path: Path,
    backup_dir: Path,
    output_dir: Path,
    expected_total: int = EXPECTED_TOTAL_FRAMES,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """备份最新 48 份人工标注，并在新独立目录合并（仅应用两处授权 bbox 修复）。"""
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
    if not b16_targets or len(set(b16_targets)) != len(b16_targets) or not set(b16_targets) <= set(expected_indices):
        raise AcceptanceError("B1.6 manifest target_frames 非法")
    original_frames = sorted(set(expected_indices) - set(b16_targets))
    if len(original_frames) + len(b16_targets) != len(expected_indices):
        raise AcceptanceError("原 26 帧与最新 22 帧不能无重复覆盖 48 帧")

    backup_dir.mkdir(parents=True, exist_ok=False)
    (backup_dir / "original_26").mkdir(parents=True, exist_ok=False)
    (backup_dir / "updated_22").mkdir(parents=True, exist_ok=False)
    output_dir.mkdir(parents=True, exist_ok=False)
    images_dir = output_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=False)

    backup_entries: list[dict[str, Any]] = []
    merge_frames: list[dict[str, Any]] = []
    repair_records: list[dict[str, Any]] = []
    origin_counts: Counter[str] = Counter()
    source_state_counts: Counter[str] = Counter()
    saved_repairs: dict[int, dict[str, Any]] = {}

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
        if not src_json.is_file() or not src_png.is_file():
            raise AcceptanceError(f"缺少源文件 f{fi}: {src_json} / {src_png}")
        src_json_bytes = src_json.read_bytes()
        src_json_sha = sha256_file(src_json)
        src_png_sha = sha256_file(src_png)
        if src_png_sha != frame_meta.get("sha256"):
            raise AcceptanceError(f"源 PNG SHA256 与元数据不一致: {src_png}")
        native = _read_json(src_json)
        source_state = classify_frame_state(native)["state"]
        source_state_counts[source_state] += 1
        origin_counts[origin] += 1

        backup_json = backup_subdir / f"{stem}.json"
        shutil.copy2(src_json, backup_json)
        if backup_json.read_bytes() != src_json_bytes:
            raise AcceptanceError(f"备份后字节不一致: {backup_json}")
        backup_entries.append(
            {
                "frame_index": fi,
                "set": "original_26" if origin == "preannotation_batch" else "updated_22",
                "origin": origin,
                "source_json": str(src_json),
                "source_json_sha256": src_json_sha,
                "source_png": str(src_png),
                "source_png_sha256": src_png_sha,
                "backup_json": str(backup_json),
                "backup_json_sha256": sha256_file(backup_json),
                "bytes": src_json.stat().st_size,
                "verified_identical": True,
                "native_state": source_state,
                "checked": native.get("checked"),
            }
        )

        dst_json = images_dir / f"{stem}.json"
        dst_png = images_dir / filename
        shutil.copy2(src_png, dst_png)
        if dst_png.read_bytes() != src_png.read_bytes():
            raise AcceptanceError(f"合并 PNG 字节不一致: {dst_png}")
        repair_record: dict[str, Any] | None = None
        if fi in AUTHORIZED_REPAIRS:
            patched, repair_record = apply_authorized_repair(native, fi)
            raw_text = src_json_bytes.decode("utf-8")
            newline = "\r\n" if "\r\n" in raw_text else "\n"
            trailing = raw_text[len(raw_text.rstrip("\r\n")) :]
            original_reserialized = json.dumps(native, ensure_ascii=False, indent=2).replace("\n", newline) + trailing
            if original_reserialized != raw_text:
                raise AcceptanceError(f"f{fi} 源 JSON 无法按原换行格式无损重序列化，拒绝最小修复")
            patched_text = json.dumps(patched, ensure_ascii=False, indent=2).replace("\n", newline) + trailing
            patched_bytes = patched_text.encode("utf-8")
            dst_json.write_bytes(patched_bytes)
            if _read_json(dst_json) != patched:
                raise AcceptanceError(f"f{fi} 修复后 JSON 回读不一致")
            repair_record.update(
                {
                    "source_json_sha256": src_json_sha,
                    "output_json_sha256": sha256_file(dst_json),
                    "source_png_sha256": src_png_sha,
                    "line_ending_preserved": newline == "\r\n",
                    "reserialization_identical_before_repair": True,
                    "byte_size_before": len(src_json_bytes),
                    "byte_size_after": len(patched_bytes),
                    "source_png_unchanged": True,
                }
            )
            repair_records.append(repair_record)
            saved_repairs[fi] = repair_record
        else:
            dst_json.write_bytes(src_json_bytes)
            if dst_json.read_bytes() != src_json_bytes:
                raise AcceptanceError(f"合并 JSON 字节不一致: {dst_json}")

        output_native = _read_json(dst_json)
        merge_frames.append(
            {
                "frame_index": fi,
                "filename": filename,
                "origin": origin,
                "source_json": str(src_json),
                "source_json_sha256": src_json_sha,
                "source_png": str(src_png),
                "source_png_sha256": src_png_sha,
                "output_json": str(dst_json),
                "output_json_sha256": sha256_file(dst_json),
                "output_png": str(dst_png),
                "output_png_sha256": sha256_file(dst_png),
                "repaired": fi in AUTHORIZED_REPAIRS,
                "repair_record": repair_record,
                "source_state": source_state,
                "output_state": classify_frame_state(output_native)["state"],
                "checked": output_native.get("checked"),
                "shape_count": len(output_native.get("shapes") or []),
            }
        )

    output_json_stems = {path.stem for path in images_dir.glob("*.json")}
    output_png_stems = {path.stem for path in images_dir.glob("*.png")}
    expected_stems = {Path(item["filename"]).stem for item in frame_metas}
    if output_json_stems != output_png_stems or output_json_stems != expected_stems:
        raise AcceptanceError("合并目录不满足 48 图片/JSON 一一对应")
    if len(output_json_stems) != expected_total:
        raise AcceptanceError("合并目录文件数量不等于预期")
    # 修复只允许发生在授权帧，其他帧必须与源字节一致
    for entry in merge_frames:
        if not entry["repaired"] and entry["output_json_sha256"] != entry["source_json_sha256"]:
            raise AcceptanceError(f"非授权帧 f{entry['frame_index']} JSON 字节发生变化")
    # 源文件未被修改复核
    for entry in backup_entries:
        if sha256_file(Path(entry["source_json"])) != entry["source_json_sha256"]:
            raise AcceptanceError(f"源 JSON 在操作中被修改: {entry['source_json']}")
        if sha256_file(Path(entry["source_png"])) != entry["source_png_sha256"]:
            raise AcceptanceError(f"源 PNG 在操作中被修改: {entry['source_png']}")

    created_at = _utc_now()
    backup_manifest = {
        "schema_version": "1.0",
        "stage": "B1.7.1",
        "created_at_utc": created_at,
        "tool": "scripts/eating_b17_1_final_acceptance.py",
        "purpose": "修复前备份 Eating 原 26 张完整人工标注与 B1.6 目录最新 22 张人工标注（JSON）+ PNG/SHA256 记录",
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
        "stage": "B1.7.1",
        "created_at_utc": created_at,
        "tool": "scripts/eating_b17_1_final_acceptance.py",
        "video_key": "eating",
        "source_policy": "只读源目录；原 26 帧来自 preannotation_batch/eating，最新 22 帧来自 propagation_eating_b16/images；不修改源目录",
        "repair_authorization": {
            "authorized_frames": [149, 203],
            "authorized_change": "仅 f149 shapes[1]、f203 shapes[1] (group_id=2) 的 points[1][0] 与 points[2][0] 从 2560.2307692307695 改为 2560.0；其他坐标与人工属性不变",
            "repair_records": repair_records,
        },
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
            "source_state_counts": dict(source_state_counts),
            "repaired_frames": len(repair_records),
            "duplicate_frame_indices": 0,
            "missing_frames": 0,
        },
        "frames": merge_frames,
        "note": "合并输出在新独立目录中仅应用两处授权 bbox 修复；不自动补全任何属性，不自动标记复核。",
    }
    _write_json_exclusive(output_dir / "merge_manifest.json", merge_manifest)
    return backup_manifest, merge_manifest


def evaluate_previous_missing_fields(
    b17_audit_path: Path,
    latest_dir: Path,
) -> dict[str, Any]:
    """核对 B1.7 审计中缺失的字段在当前最新人工标注中的状态。"""
    if not b17_audit_path.is_file():
        return {"checked": False, "reason": f"B1.7 acceptance_audit.json 不存在: {b17_audit_path}"}
    previous = _read_json(b17_audit_path)
    missing = previous.get("native_audit", {}).get("missing_fields", [])
    results: list[dict[str, Any]] = []
    for item in missing:
        fi = int(item["frame_index"])
        shape_index = int(item["shape_index"])
        field = item["field"]
        data = _read_json(latest_dir / f"{_frame_filename(fi)}.json")
        audit = audit_native_frame(fi, data)
        shape = audit["shapes"][shape_index]
        record: dict[str, Any] = {
            "frame_index": fi,
            "shape_index": shape_index,
            "field": field,
            "previous_group_id": item.get("group_id"),
        }
        if field == "group_id":
            if shape["group_id"] is not None:
                status, value = "filled_valid", f"cat_{shape['group_id']:02d}"
            else:
                status, value = "still_missing", None
        elif field == "visibility":
            active = shape["visibility_active"]
            if len(active) == 0:
                status, value = "still_missing", None
            elif len(active) == 1:
                status, value = "filled_valid", active[0]
            else:
                status, value = "invalid_multiple_flags", list(active)
        else:
            tokens = shape["occluded_by_tokens"]
            if len(tokens) == 0:
                status, value = "still_missing", None
            else:
                status = "filled_valid" if _occ_tokens_valid(tokens) else "invalid_value"
                value = _occluded_by_value(tokens)
        record["status"] = status
        record["value"] = value
        results.append(record)
    counts = Counter(record["status"] for record in results)
    return {
        "checked": True,
        "source_audit": str(b17_audit_path),
        "source_audit_sha256": sha256_file(b17_audit_path),
        "previous_missing_total": len(missing),
        "now_filled_valid": counts.get("filled_valid", 0),
        "now_invalid_multiple_or_value": counts.get("invalid_multiple_flags", 0) + counts.get("invalid_value", 0),
        "now_still_missing": counts.get("still_missing", 0),
        "status_counts": dict(counts),
        "details": results,
    }


def conversion_diagnostics_b171(images_dir: Path, metadata_path: Path) -> dict[str, Any]:
    """现有转换器对修复后合并目录的只读诊断（不写入任何转换结果）。"""
    metadata = _read_json(metadata_path)
    frame_metas = {int(item["frame_index"]): item for item in metadata["frames"]}
    annotator = "b171_final_acceptance_diagnostic"
    direct_error = None
    try:
        annotation, report = convert_native_annotations(
            images_dir, metadata_path, annotator=annotator, allow_missing_native=False
        )
        direct: dict[str, Any] = {"ok": True, "report": report, "frames": len(annotation.get("frames", []))}
    except ConversionError as exc:
        direct_error = str(exc)
        direct = {"ok": False, "error": direct_error}
    per_frame_errors: list[dict[str, Any]] = []
    converted_frames = 0
    converted_objects = 0
    for fi in sorted(frame_metas):
        native = _read_json(images_dir / f"{_frame_filename(fi)}.json")
        warnings: list[str] = []
        try:
            _frame, count = _convert_native_frame(
                native,
                metadata=metadata,
                frame_meta=frame_metas[fi],
                annotator=annotator,
                warnings=warnings,
            )
            converted_frames += 1
            converted_objects += count
        except ConversionError as exc:
            per_frame_errors.append({"frame_index": fi, "error": str(exc)})
    return {
        "direct_converter_attempt": direct,
        "per_frame_conversion": {
            "frames_converted_ok": converted_frames,
            "objects_converted_ok": converted_objects,
            "errors": per_frame_errors,
        },
        "note": "严格转换器/校验器修复后：unfilled_fields 占位记录在 --require-complete/--require-reviewed 下会报错；本阶段不修改 f202 等未授权问题。",
    }


def run_b171_acceptance(
    *,
    source_dir: Path = SOURCE_EATING_DIR,
    b16_dir: Path = B16_EATING_DIR,
    metadata_path: Path = METADATA_PATH,
    b16_manifest_path: Path = B16_MANIFEST_PATH,
    b16_backup_manifest_path: Path = B16_BACKUP_MANIFEST_PATH,
    b17_audit_path: Path = B17_ACCEPTANCE_AUDIT_PATH,
    b17_backup_manifest_path: Path = B17_BACKUP_MANIFEST_PATH,
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
) -> dict[str, Any]:
    scan_before = {
        "preannotation_batch_eating": scan_directory_states(source_dir),
        "propagation_eating_b16": scan_directory_states(b16_dir),
    }
    source_batch_check = verify_source_batch_against_b16_backup(b16_backup_manifest_path)
    changed_since_b17: list[int] = []
    if b17_backup_manifest_path.is_file():
        b17_backup = _read_json(b17_backup_manifest_path)
        old_entries = {
            int(entry["frame_index"]): entry
            for entry in b17_backup.get("entries", [])
            if entry.get("set") == "updated_22"
        }
        for fi, entry in old_entries.items():
            current = b16_dir / f"{_frame_filename(fi)}.json"
            if not current.is_file() or sha256_file(current) != entry.get("source_json_sha256"):
                changed_since_b17.append(fi)
    backup_manifest, merge_manifest = prepare_b171(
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
    # 源文件在操作后再次核对
    sources_unchanged = True
    for entry in backup_manifest["entries"]:
        if sha256_file(Path(entry["source_json"])) != entry["source_json_sha256"]:
            sources_unchanged = False
        if sha256_file(Path(entry["source_png"])) != entry["source_png_sha256"]:
            sources_unchanged = False
    audit = {
        "schema_version": "1.0",
        "stage": "B1.7.1",
        "created_at_utc": _utc_now(),
        "tool": "scripts/eating_b17_1_final_acceptance.py",
        "video_key": "eating",
        "not_ground_truth_mutation": True,
        "metadata_path": str(metadata_path),
        "metadata_sha256": sha256_file(metadata_path),
        "backup_manifest_path": str(backup_dir / "backup_manifest.json"),
        "backup_manifest_sha256": sha256_file(backup_dir / "backup_manifest.json"),
        "merge_manifest_path": str(output_dir / "merge_manifest.json"),
        "merge_manifest_sha256": sha256_file(output_dir / "merge_manifest.json"),
        "source_batch_143_vs_b16_backup": source_batch_check,
        "b16_frames_changed_since_b17_backup": sorted(changed_since_b17),
        "sources_unchanged_after_merge": sources_unchanged,
        "backup_counts": backup_manifest["counts"],
        "merge_counts": merge_manifest["counts"],
        "authorized_repairs": merge_manifest["repair_authorization"]["repair_records"],
        "previous_missing_fields_recheck": evaluate_previous_missing_fields(b17_audit_path, b16_dir),
        "native_audit": audit_summary,
        "b16_effect_stats": compute_b16_effect_stats(b16_manifest_path, b16_dir),
        "conversion_diagnostics": conversion_diagnostics_b171(images_dir, metadata_path),
    }
    _write_json_exclusive(output_dir / "acceptance_audit.json", audit)
    return audit


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stage B1.7.1 Eating 最终修复与重新验收")
    parser.add_argument("--backup-dir", default=str(DEFAULT_BACKUP_DIR))
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR))
    parser.add_argument("--source-dir", default=str(SOURCE_EATING_DIR))
    parser.add_argument("--b16-dir", default=str(B16_EATING_DIR))
    parser.add_argument("--metadata", default=str(METADATA_PATH))
    parser.add_argument("--b16-manifest", default=str(B16_MANIFEST_PATH))
    parser.add_argument("--b16-backup-manifest", default=str(B16_BACKUP_MANIFEST_PATH))
    parser.add_argument("--b17-audit", default=str(B17_ACCEPTANCE_AUDIT_PATH))
    parser.add_argument("--b17-backup-manifest", default=str(B17_BACKUP_MANIFEST_PATH))
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        audit = run_b171_acceptance(
            source_dir=Path(args.source_dir),
            b16_dir=Path(args.b16_dir),
            metadata_path=Path(args.metadata),
            b16_manifest_path=Path(args.b16_manifest),
            b16_backup_manifest_path=Path(args.b16_backup_manifest),
            b17_audit_path=Path(args.b17_audit),
            b17_backup_manifest_path=Path(args.b17_backup_manifest),
            backup_dir=Path(args.backup_dir),
            output_dir=Path(args.output_dir),
        )
    except (AcceptanceError, ConversionError, OSError, ValueError, KeyError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    summary = {
        "stage": "B1.7.1",
        "video_key": "eating",
        "backup_manifest": str(Path(args.backup_dir) / "backup_manifest.json"),
        "merge_manifest": str(Path(args.output_dir) / "merge_manifest.json"),
        "audit": str(Path(args.output_dir) / "acceptance_audit.json"),
        "native_state_counts": audit["native_audit"]["state_counts"],
        "reviewed_count": audit["native_audit"]["reviewed_count"],
        "missing_fields_count": audit["native_audit"]["missing_fields_count"],
        "bbox_oob_count": audit["native_audit"]["bbox_oob_count"],
        "hard_issue_count": audit["native_audit"]["hard_issue_count"],
        "strict_acceptance_passed": audit["native_audit"]["strict_acceptance_passed"],
        "strict_acceptance_reasons": audit["native_audit"]["strict_acceptance_reasons"],
        "previous_missing": {
            key: audit["previous_missing_fields_recheck"].get(key)
            for key in (
                "previous_missing_total",
                "now_filled_valid",
                "now_invalid_multiple_or_value",
                "now_still_missing",
            )
        },
        "ai_filled_retained": audit["b16_effect_stats"]["ai_filled"]["retained"],
        "ai_filled_total": audit["b16_effect_stats"]["ai_filled"]["total"],
        "original_blank": audit["b16_effect_stats"]["original_blank"],
        "not_ground_truth": True,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
