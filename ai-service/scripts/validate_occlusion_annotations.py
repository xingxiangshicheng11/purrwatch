"""Stage B1：人工遮挡标注 JSON 校验工具。

用法（在 ai-service/ 下）：
  python scripts/validate_occlusion_annotations.py --annotations outputs/occlusion_study/annotations/Multiple_cats.json
  python scripts/validate_occlusion_annotations.py --annotations ... --metadata ... --require-complete

默认接受空白模板（状态 blank_template）与进行中的数据（in_progress），但会检查字段、枚举、
元数据一致性与 bbox 合法性；--require-complete 要求不存在空白帧，--require-reviewed 要求
所有帧 review_status 均为 reviewed。
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Sequence

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from app.tracking_main import frame_timestamp_ms  # noqa: E402

ALLOWED_VISIBILITY = ("visible", "partial", "heavy", "unknown")
ALLOWED_OCCLUSION_LEVELS = ("none", "low", "medium", "high", "unknown")
ALLOWED_REVIEW_STATUS = ("pending", "reviewed", "uncertain")
REQUIRED_FRAME_KEYS = (
    "video",
    "frame_index",
    "timestamp_ms",
    "image_filename",
    "visible_cat_count",
    "occlusion_level",
    "objects",
    "annotator",
    "review_status",
    "notes",
)
REQUIRED_OBJECT_KEYS = ("object_id", "bbox", "visibility", "occluded_by")
OBJECT_ID_RE = re.compile(r"^cat_\d{2,}$")
ALLOWED_OCCLUDED_BY_KEYWORDS = {"unknown", "other"}


@dataclass
class ValidationResult:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    status: str = "invalid"
    video: str = ""
    total_frames: int = 0
    blank_frames: int = 0
    annotated_frames: int = 0
    reviewed_frames: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["ok"] = self.ok
        return data


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def is_blank_frame(frame: dict[str, Any]) -> bool:
    """判断帧是否仍为空白模板（不依赖任何自动/人工标注结果）。"""
    return (
        frame.get("visible_cat_count") is None
        and frame.get("objects") == []
        and frame.get("annotator") in ("", None)
        and frame.get("review_status") == "pending"
        and frame.get("notes") in ("", None)
        and frame.get("occlusion_level") == "unknown"
    )


def _build_metadata_index(metadata: Any) -> tuple[list[str], dict[str, Any], dict[int, dict[str, Any]]]:
    errors: list[str] = []
    if not isinstance(metadata, dict):
        return ["元数据根节点应为对象"], {}, {}
    video = metadata.get("video")
    fps = metadata.get("fps")
    width = metadata.get("width")
    height = metadata.get("height")
    frames = metadata.get("frames")
    if not isinstance(video, str) or not video:
        errors.append("元数据缺少有效 video")
    if not _is_number(fps) or float(fps) <= 0:
        errors.append("元数据 fps 必须为正数")
    if not _is_int(width) or width <= 0:
        errors.append("元数据 width 必须为正整数")
    if not _is_int(height) or height <= 0:
        errors.append("元数据 height 必须为正整数")
    if not isinstance(frames, list) or not frames:
        errors.append("元数据 frames 必须为非空列表")
        return errors, metadata, {}

    index: dict[int, dict[str, Any]] = {}
    for position, item in enumerate(frames):
        prefix = f"元数据 frames[{position}]"
        if not isinstance(item, dict):
            errors.append(f"{prefix} 应为对象")
            continue
        frame_index = item.get("frame_index")
        timestamp_ms = item.get("timestamp_ms")
        filename = item.get("filename")
        if not _is_int(frame_index) or frame_index < 1:
            errors.append(f"{prefix}.frame_index 应为 >=1 的整数")
            continue
        if frame_index in index:
            errors.append(f"{prefix} frame_index 重复: {frame_index}")
            continue
        if not _is_int(timestamp_ms) or timestamp_ms < 0:
            errors.append(f"{prefix}.timestamp_ms 应为 >=0 的整数")
            continue
        if not isinstance(filename, str) or not filename:
            errors.append(f"{prefix}.filename 应为非空字符串")
            continue
        if not errors and _is_number(fps):
            expected_ts = frame_timestamp_ms(frame_index, float(fps))
            if timestamp_ms != expected_ts:
                errors.append(
                    f"{prefix}.timestamp_ms={timestamp_ms} 与公式计算值 {expected_ts} 不一致（frame_index={frame_index}, fps={fps}）"
                )
        index[frame_index] = item
    return errors, metadata, index


def _validate_bbox(value: Any, *, width: int, height: int, where: str, errors: list[str]) -> None:
    if not isinstance(value, list) or len(value) != 4:
        errors.append(f"{where}.bbox 应为 [x1, y1, x2, y2] 四个数字的列表")
        return
    if not all(_is_number(v) for v in value):
        errors.append(f"{where}.bbox 四项必须均为有限数字（不能是字符串/布尔/NaN/Inf）")
        return
    x1, y1, x2, y2 = (float(v) for v in value)
    if x1 >= x2 or y1 >= y2:
        errors.append(f"{where}.bbox 应满足 x1 < x2 且 y1 < y2，实际为 {value}")
        return
    if x1 < 0 or y1 < 0 or x2 > width or y2 > height:
        errors.append(f"{where}.bbox 超出图片边界 {width}x{height}: {value}")


def _validate_object_id(value: Any, *, where: str, errors: list[str]) -> bool:
    if not isinstance(value, str) or not (value == "unknown" or OBJECT_ID_RE.fullmatch(value)):
        errors.append(f"{where}.object_id 必须是 cat_01/cat_02 格式或 'unknown'，实际为 {value!r}")
        return False
    return True


def _validate_occluded_by(value: Any, *, object_id: Any, where: str, errors: list[str]) -> None:
    """校验 occluded_by：兼容历史标量，并支持多外部遮挡来源列表。

    允许：
    - None（无外部遮挡）
    - "unknown" / "other" / "cat_XX"（历史标量，单选语义）
    - 长度 >= 2 的列表，元素为 "other" 或 "cat_XX"（多只猫/猫+物体组合）
    禁止：指向自身、重复来源、列表包含 none/null/unknown、空列表、单元素列表、非法元素。
    """
    if value is None:
        return
    if isinstance(value, str):
        if value in ALLOWED_OCCLUDED_BY_KEYWORDS:
            return
        if OBJECT_ID_RE.fullmatch(value):
            if isinstance(object_id, str) and value == object_id:
                errors.append(f"{where}.occluded_by 不能指向自身 {value!r}")
            return
        errors.append(
            f"{where}.occluded_by 必须为 null、'unknown'、'other'、cat_XX 身份或多遮挡来源列表，实际为 {value!r}"
        )
        return
    if isinstance(value, list):
        if len(value) < 2:
            errors.append(
                f"{where}.occluded_by 多遮挡来源列表至少需要 2 个不同来源；单一来源请使用字符串或 null，实际为 {value!r}"
            )
            return
        seen_sources: set[str] = set()
        for index, item in enumerate(value):
            item_where = f"{where}.occluded_by[{index}]"
            if not isinstance(item, str):
                errors.append(f"{item_where} 必须为 'other' 或 cat_XX 字符串，实际为 {item!r}")
                continue
            if item == "unknown":
                errors.append(f"{item_where}='unknown' 不能与其他遮挡来源同时选择；仅来源未知时请使用字符串 'unknown'")
                continue
            if item in {"none", "null", "no"}:
                errors.append(f"{item_where}={item!r} 非法：无外部遮挡请使用 null（none），且不能与其他来源同时选择")
                continue
            if item == "other":
                if item in seen_sources:
                    errors.append(f"{where}.occluded_by 遮挡来源重复: 'other'")
                seen_sources.add(item)
                continue
            if OBJECT_ID_RE.fullmatch(item):
                if isinstance(object_id, str) and item == object_id:
                    errors.append(f"{where}.occluded_by 不能指向自身 {item!r}")
                    continue
                if item in seen_sources:
                    errors.append(f"{where}.occluded_by 遮挡来源重复: {item!r}")
                seen_sources.add(item)
                continue
            errors.append(f"{item_where} 必须为 'other' 或 cat_XX，实际为 {item!r}")
        return
    errors.append(
        f"{where}.occluded_by 必须为 null、字符串（'unknown'/'other'/cat_XX）或多遮挡来源列表，实际为 {value!r}"
    )


def _validate_objects(
    objects: list[Any],
    *,
    width: int,
    height: int,
    frame_prefix: str,
    errors: list[str],
) -> None:
    seen_ids: set[str] = set()
    for index, obj in enumerate(objects):
        where = f"{frame_prefix}.objects[{index}]"
        if not isinstance(obj, dict):
            errors.append(f"{where} 应为对象")
            continue
        for key in REQUIRED_OBJECT_KEYS:
            if key not in obj:
                errors.append(f"{where} 缺少必填字段 {key}")
        object_id = obj.get("object_id")
        if "object_id" in obj:
            valid_id = _validate_object_id(object_id, where=where, errors=errors)
            if valid_id and isinstance(object_id, str) and object_id != "unknown":
                if object_id in seen_ids:
                    errors.append(f"{where}.object_id 在同一帧内重复: {object_id}")
                seen_ids.add(object_id)
        if "bbox" in obj:
            _validate_bbox(obj.get("bbox"), width=width, height=height, where=where, errors=errors)
        if "visibility" in obj:
            visibility = obj.get("visibility")
            if visibility not in ALLOWED_VISIBILITY:
                errors.append(f"{where}.visibility 非法: {visibility!r}，允许值: {list(ALLOWED_VISIBILITY)}")
        if "occluded_by" in obj:
            _validate_occluded_by(obj.get("occluded_by"), object_id=object_id, where=where, errors=errors)


def validate_annotations(
    annotation: Any,
    metadata: Any,
    *,
    require_complete: bool = False,
    require_reviewed: bool = False,
) -> ValidationResult:
    """校验一份人工标注 JSON 与对应元数据，返回结构化结果。"""
    result = ValidationResult()
    meta_errors, meta, meta_index = _build_metadata_index(metadata)
    if meta_errors:
        result.errors.extend(meta_errors)
        return result

    video = meta["video"]
    fps = float(meta["fps"])
    width = int(meta["width"])
    height = int(meta["height"])
    result.video = video
    result.total_frames = len(meta_index)

    if not isinstance(annotation, dict):
        result.errors.append("标注 JSON 根节点应为对象")
        return result

    if "video" not in annotation:
        result.errors.append("标注 JSON 缺少必填字段 video")
    elif annotation.get("video") != video:
        result.errors.append(f"标注 video={annotation.get('video')!r} 与元数据 video={video!r} 不一致")

    frames = annotation.get("frames")
    if not isinstance(frames, list):
        result.errors.append("标注 JSON 缺少 frames 列表")
        return result

    output_dir_raw = None
    extraction = meta.get("extraction")
    if isinstance(extraction, dict):
        output_dir_raw = extraction.get("output_dir")
    image_dir = Path(output_dir_raw) if isinstance(output_dir_raw, str) and output_dir_raw else None

    seen_frame_indices: set[int] = set()
    seen_order: list[int] = []
    for position, frame in enumerate(frames):
        prefix = f"frames[{position}]"
        if not isinstance(frame, dict):
            result.errors.append(f"{prefix} 应为对象")
            continue
        missing = [key for key in REQUIRED_FRAME_KEYS if key not in frame]
        for key in missing:
            result.errors.append(f"{prefix} 缺少必填字段 {key}")

        frame_index = frame.get("frame_index")
        if not _is_int(frame_index) or frame_index < 1:
            result.errors.append(f"{prefix}.frame_index 应为 >=1 的整数，实际为 {frame_index!r}")
            continue
        prefix = f"frames[{position}] (frame_index={frame_index})"
        if frame_index in seen_frame_indices:
            result.errors.append(f"{prefix} frame_index 重复")
            continue
        seen_frame_indices.add(frame_index)
        seen_order.append(frame_index)
        meta_frame = meta_index.get(frame_index)
        if meta_frame is None:
            result.errors.append(f"{prefix} 在元数据中不存在（可能不是本批抽帧候选帧）")
            continue

        if "video" in frame and frame.get("video") != video:
            result.errors.append(f"{prefix}.video={frame.get('video')!r} 与元数据 video={video!r} 不一致")

        timestamp_ms = frame.get("timestamp_ms")
        if "timestamp_ms" in frame:
            if not _is_int(timestamp_ms) or timestamp_ms < 0:
                result.errors.append(f"{prefix}.timestamp_ms 应为 >=0 的整数，实际为 {timestamp_ms!r}")
            else:
                expected_from_metadata = meta_frame["timestamp_ms"]
                expected_from_formula = frame_timestamp_ms(frame_index, fps)
                if timestamp_ms != expected_from_metadata:
                    result.errors.append(
                        f"{prefix}.timestamp_ms={timestamp_ms} 与元数据 {expected_from_metadata} 不一致"
                    )
                if timestamp_ms != expected_from_formula:
                    result.errors.append(
                        f"{prefix}.timestamp_ms={timestamp_ms} 与公式计算值 {expected_from_formula} 不一致"
                    )

        if "image_filename" in frame:
            image_filename = frame.get("image_filename")
            if not isinstance(image_filename, str) or image_filename != meta_frame["filename"]:
                result.errors.append(
                    f"{prefix}.image_filename 应与元数据 filename={meta_frame['filename']!r} 一致，实际为 {image_filename!r}"
                )
            elif image_dir is not None and not (image_dir / image_filename).is_file():
                result.errors.append(f"{prefix} 对应图片文件不存在: {image_dir / image_filename}")

        occlusion_level = frame.get("occlusion_level") if "occlusion_level" in frame else None
        if "occlusion_level" in frame and occlusion_level not in ALLOWED_OCCLUSION_LEVELS:
            result.errors.append(
                f"{prefix}.occlusion_level 非法: {occlusion_level!r}，允许值: {list(ALLOWED_OCCLUSION_LEVELS)}"
            )

        review_status = frame.get("review_status") if "review_status" in frame else None
        if "review_status" in frame and review_status not in ALLOWED_REVIEW_STATUS:
            result.errors.append(
                f"{prefix}.review_status 非法: {review_status!r}，允许值: {list(ALLOWED_REVIEW_STATUS)}"
            )

        annotator = frame.get("annotator")
        if "annotator" in frame and not isinstance(annotator, str):
            result.errors.append(f"{prefix}.annotator 应为字符串")
        notes = frame.get("notes")
        if "notes" in frame and not isinstance(notes, str):
            result.errors.append(f"{prefix}.notes 应为字符串")

        visible_cat_count = frame.get("visible_cat_count")
        if (
            "visible_cat_count" in frame
            and visible_cat_count is not None
            and (not _is_int(visible_cat_count) or visible_cat_count < 0)
        ):
            result.errors.append(f"{prefix}.visible_cat_count 应为 null 或 >=0 的整数，实际为 {visible_cat_count!r}")

        objects = frame.get("objects")
        if "objects" in frame and not isinstance(objects, list):
            result.errors.append(f"{prefix}.objects 应为列表，实际为 {type(objects).__name__}")

        # 仅有字段齐全且关键类型正确时才能可靠判断是否空白模板
        can_classify = not missing and isinstance(objects, list) and isinstance(annotator, str)
        if can_classify and is_blank_frame(frame):
            result.blank_frames += 1
            continue

        if not isinstance(objects, list):
            continue
        if isinstance(annotator, str) and not annotator.strip():
            result.errors.append(f"{prefix} 为非空白帧，annotator 不能为空")
        if not _is_int(visible_cat_count) or visible_cat_count < 0:
            result.errors.append(f"{prefix} 为非空白帧，visible_cat_count 必须为 >=0 的整数")
        elif visible_cat_count != len(objects):
            result.errors.append(
                f"{prefix}.visible_cat_count={visible_cat_count} 与 objects 数量 {len(objects)} 不一致"
            )
        _validate_objects(objects, width=width, height=height, frame_prefix=prefix, errors=result.errors)
        result.annotated_frames += 1
        if review_status == "reviewed":
            result.reviewed_frames += 1

    if seen_order != sorted(seen_order):
        result.warnings.append("frames 未按 frame_index 升序排列（不影响合法性，但模板通常按升序）")
    missing_frames = sorted(set(meta_index) - seen_frame_indices)
    extra_frames = sorted(seen_frame_indices - set(meta_index))
    if missing_frames:
        result.errors.append(f"缺少元数据中的候选帧标注: {missing_frames}")
    if extra_frames:
        result.errors.append(f"包含元数据中不存在的帧号: {extra_frames}")
    if len(frames) != len(meta_index) and not missing_frames and not extra_frames and not result.errors:
        result.errors.append(f"标注帧数 {len(frames)} 与元数据帧数 {len(meta_index)} 不一致")

    if require_complete or require_reviewed:
        # 严格验收：区分“人工明确勾选的 unknown”与“原生字段未填写被转换器默认置为 unknown”。
        # 只有转换器记录了 unfilled_fields / unfilled_frame_fields 的占位值才视为未填写；
        # 明确勾选 visibility_unknown / occluded_by_unknown / occlusion_unknown 不产生占位记录，允许通过。
        unfilled_objects = annotation.get("unfilled_fields")
        unfilled_frame_fields = annotation.get("unfilled_frame_fields")
        if unfilled_objects is not None and not isinstance(unfilled_objects, list):
            result.errors.append("annotation.unfilled_fields 应为列表")
        elif isinstance(unfilled_objects, list) and unfilled_objects:
            previews: list[str] = []
            for item in unfilled_objects:
                if isinstance(item, dict):
                    fields = item.get("fields")
                    fields_text = ",".join(str(field) for field in fields) if isinstance(fields, list) else str(fields)
                    previews.append(
                        f"frame_index={item.get('frame_index')}.shapes[{item.get('shape_index')}]({fields_text})"
                    )
                else:
                    previews.append(str(item))
            preview_text = "; ".join(previews[:12])
            if len(previews) > 12:
                preview_text += f"; ...（共 {len(previews)} 项）"
            result.errors.append(
                f"存在 {len(unfilled_objects)} 个对象包含未填写的原生属性（转换器默认置为 unknown 仅作占位，"
                f"不等同于人工明确填写，不能视为已确认/已复核）: {preview_text}"
            )
        if unfilled_frame_fields is not None and not isinstance(unfilled_frame_fields, list):
            result.errors.append("annotation.unfilled_frame_fields 应为列表")
        elif isinstance(unfilled_frame_fields, list) and unfilled_frame_fields:
            previews = []
            for item in unfilled_frame_fields:
                if isinstance(item, dict):
                    fields = item.get("fields")
                    fields_text = ",".join(str(field) for field in fields) if isinstance(fields, list) else str(fields)
                    previews.append(f"frame_index={item.get('frame_index')}({fields_text})")
                else:
                    previews.append(str(item))
            preview_text = "; ".join(previews[:12])
            if len(previews) > 12:
                preview_text += f"; ...（共 {len(previews)} 帧）"
            result.errors.append(
                f"存在 {len(unfilled_frame_fields)} 个帧级未填写的原生属性（转换器默认置为 unknown 仅作占位，"
                f"不等同于人工明确填写，不能视为已确认/已复核）: {preview_text}"
            )
    if require_complete and result.blank_frames > 0:
        result.errors.append(f"仍有 {result.blank_frames} 个空白模板帧，未满足 --require-complete")
    if require_reviewed and result.reviewed_frames < result.total_frames:
        result.errors.append(
            f"仅 {result.reviewed_frames}/{result.total_frames} 帧 review_status=reviewed，未满足 --require-reviewed"
        )

    if result.errors:
        result.status = "invalid"
    elif result.total_frames > 0 and result.blank_frames == result.total_frames:
        result.status = "blank_template"
    elif result.blank_frames > 0:
        result.status = "in_progress"
    elif result.reviewed_frames == result.total_frames:
        result.status = "reviewed"
    else:
        result.status = "annotated"
    return result


def infer_metadata_path(annotation_path: Path) -> Path:
    candidate = annotation_path.parent.parent / "metadata" / f"{annotation_path.stem}.json"
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(f"未提供 --metadata，且无法推断对应元数据（期望 {candidate}）")


def load_json(path: Path) -> Any:
    if not path.is_file():
        raise FileNotFoundError(f"文件不存在: {path}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 解析失败: {path}: {exc}") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="校验 Stage B1 人工遮挡标注 JSON 与抽帧元数据一致性")
    parser.add_argument("--annotations", required=True, help="人工标注/空白模板 JSON 路径")
    parser.add_argument("--metadata", default=None, help="对应元数据 JSON 路径（缺省时尝试推断 metadata/<stem>.json）")
    parser.add_argument("--require-complete", action="store_true", help="要求不存在空白模板帧")
    parser.add_argument("--require-reviewed", action="store_true", help="要求全部帧 review_status=reviewed")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出校验摘要（便于脚本消费）")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    annotation_path = Path(args.annotations)
    try:
        metadata_path = Path(args.metadata) if args.metadata else infer_metadata_path(annotation_path)
        annotation = load_json(annotation_path)
        metadata = load_json(metadata_path)
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2

    result = validate_annotations(
        annotation,
        metadata,
        require_complete=args.require_complete,
        require_reviewed=args.require_reviewed,
    )
    if args.json:
        print(json.dumps(result.as_dict(), ensure_ascii=False, indent=2))
    else:
        tag = "OK" if result.ok else "FAIL"
        print(
            f"[{tag}] 状态={result.status} 视频={result.video or '?'} 帧数={result.total_frames} "
            f"空白={result.blank_frames} 已标注={result.annotated_frames} 已复核={result.reviewed_frames} "
            f"错误={len(result.errors)} 警告={len(result.warnings)}"
        )
    for warning in result.warnings:
        print(f"警告: {warning}", file=sys.stderr)
    for error in result.errors:
        print(f"错误: {error}", file=sys.stderr)
    return 0 if result.ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
