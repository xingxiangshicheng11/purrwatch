"""Stage B1.2：把 X-AnyLabeling 原生矩形标注 JSON 转换为项目人工标注格式。

设计原则：
- 仅做确定性格式转换、字段映射与对象数量统计；不猜测身份/遮挡/复核结论。
- 原生字段映射：
    shapes[].label == "cat"、shape_type == "rectangle"、points -> bbox
    shapes[].group_id (非负整数) -> object_id = cat_{group_id:02d}；为空 -> unknown（警告）
    shapes[].attributes["visibility"] 或 shapes[].flags 的 visibility_* -> visibility（单选）
    shapes[].attributes["occluded_by"] 或 shapes[].flags 的 occluded_by_* -> occluded_by
        （兼容历史标量：null / "cat_XX" / "other" / "unknown"；
         支持多外部遮挡来源：一个来源仍输出标量，多个真实来源输出排序后的列表
         ["cat_01", "cat_02"] / ["cat_02", "other"]；
         none 与 unknown 不能与其它来源同时选择；禁止指向自身；
         Label Flags 与 attributes 是同一字段的两个来源：未选择/未填写 -> unknown + 警告；
         attributes 与 flags 冲突 -> 明确报错，不自动合并/猜测）
    shapes[].attributes["occlusion_level"] 或 image flags occlusion_* -> 帧级 occlusion_level（单选）
    顶层 checked (true / false / "failed") -> review_status (reviewed / pending / uncertain)
    --annotator 参数 -> annotator（必填，非空白帧不能为空）
    顶层/形状 description、形状 flags、difficult、额外属性 -> 合并保留到 frame notes
- 缺失的原生标注文件默认报错；--allow-missing-native 仅用于试点/进行中标注，
  缺失帧保持空白待补充状态，不能冒充完成标注。
- 输出文件必须不存在，也禁止写进原生标注目录或正式 annotations/ 目录；默认写到
  metadata 目录上一级的 converted_annotations/<key>.json，绝不覆盖原生文件或空白模板。
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Sequence

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from scripts.validate_occlusion_annotations import (  # noqa: E402
    ALLOWED_OCCLUSION_LEVELS,
    ALLOWED_VISIBILITY,
    OBJECT_ID_RE,
    validate_annotations,
)

SUPPORTED_ATTRIBUTE_KEYS = ("visibility", "occluded_by", "occlusion_level")
CAT_LABEL = "cat"
IMAGE_FLAG_PREFIXES = ("occlusion_level:", "occlusion_level=", "occlusion_level_", "occlusion_")
OCCLUSION_VALUES = tuple(ALLOWED_OCCLUSION_LEVELS)

# X-AnyLabeling v4.3.5 的 Label Flags 是 shape.flags 上的布尔复选框。
# visibility 组保持单选；occluded_by 组允许勾选多个真实外部遮挡来源，
# 但 none/unknown 只能单独使用，且禁止指向自身；转换器严格校验并保留 attributes/flags 冲突报错。
VISIBILITY_FLAG_VALUES: dict[str, str] = {f"visibility_{value}": value for value in ALLOWED_VISIBILITY}
OCCLUDED_BY_FLAG_VALUES: dict[str, str | None] = {
    "occluded_by_none": None,
    **{f"occluded_by_cat_{index:02d}": f"cat_{index:02d}" for index in range(1, 9)},
    "occluded_by_other": "other",
    "occluded_by_unknown": "unknown",
}
LABEL_FLAG_KEYS = frozenset(VISIBILITY_FLAG_VALUES) | frozenset(OCCLUDED_BY_FLAG_VALUES)
OCCLUDED_BY_TERMINAL_FLAGS = frozenset({"occluded_by_none", "occluded_by_unknown"})
OCCLUDED_BY_SOURCE_FLAGS = frozenset(OCCLUDED_BY_FLAG_VALUES) ^ OCCLUDED_BY_TERMINAL_FLAGS
OccludedByValue = str | list[str] | None


class ConversionError(ValueError):
    """原生标注/元数据不满足确定性转换条件。"""


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _truthy_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0
    return False


def _format_note_value(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def _add_note(parts: list[str], text: str) -> None:
    text = text.strip()
    if text:
        parts.append(text)


def _normalize_review_status(checked: Any, where: str) -> str:
    if checked is True:
        return "reviewed"
    if checked in (False, None):
        return "pending"
    if isinstance(checked, str):
        lowered = checked.strip().lower()
        if lowered == "failed":
            return "uncertain"
        if lowered in {"true", "passed"}:
            return "reviewed"
        if lowered in {"false", "unchecked", ""}:
            return "pending"
    raise ConversionError(f"{where}: 顶层 checked 值不支持: {checked!r}（允许 true / false / 'failed'）")


def _normalize_shape_review_status(shape: dict[str, Any], where: str) -> None:
    value = shape.get("review_status")
    if value in (None, "", "pending"):
        return
    if isinstance(value, str) and value.strip().lower() == "pending":
        return
    raise ConversionError(
        f"{where}: 形状 review_status={value!r} 不是可转换的人工真值状态；"
        "请在 X-AnyLabeling 中修正/删除该对象或恢复为 pending 后重试"
    )


def _group_id_to_object_id(group_id: Any, where: str, warnings: list[str]) -> str:
    if group_id is None:
        warnings.append(f"{where}: group_id 为空，object_id 置为 unknown（待人工确认）")
        return "unknown"
    if isinstance(group_id, bool) or not isinstance(group_id, int) or group_id < 0:
        raise ConversionError(f"{where}: group_id 必须为非负整数或 null，实际为 {group_id!r}")
    return f"cat_{group_id:02d}"


def _parse_bbox(shape: dict[str, Any], *, width: int, height: int, where: str) -> list[float]:
    shape_type = shape.get("shape_type")
    if shape_type != "rectangle":
        raise ConversionError(f"{where}: 仅支持 shape_type='rectangle'，实际为 {shape_type!r}")
    points = shape.get("points")
    if not isinstance(points, list) or len(points) != 4:
        raise ConversionError(f"{where}: rectangle 的 points 应为 4 个角点 [x,y]")
    xs: list[float] = []
    ys: list[float] = []
    for index, point in enumerate(points):
        if not isinstance(point, (list, tuple)) or len(point) != 2 or not all(_is_number(v) for v in point):
            raise ConversionError(f"{where}.points[{index}] 应为两个有限数字 [x, y]")
        xs.append(float(point[0]))
        ys.append(float(point[1]))
    x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
    if x1 >= x2 or y1 >= y2:
        raise ConversionError(f"{where}: rectangle 框退化为零宽/零高: {points!r}")
    if x1 < 0 or y1 < 0 or x2 > width or y2 > height:
        raise ConversionError(f"{where}: bbox 超出图片边界 {width}x{height}: [{x1}, {y1}, {x2}, {y2}]")
    return [x1, y1, x2, y2]


def _parse_visibility(value: Any, where: str, warnings: list[str]) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        warnings.append(f"{where}: visibility 未填写，置为 unknown（待人工补充）")
        return "unknown"
    if not isinstance(value, str):
        raise ConversionError(f"{where}: visibility 应为字符串（{list(ALLOWED_VISIBILITY)}），实际为 {value!r}")
    lowered = value.strip().lower()
    if lowered not in ALLOWED_VISIBILITY:
        raise ConversionError(f"{where}: visibility={value!r} 非法，允许值: {list(ALLOWED_VISIBILITY)}")
    return lowered


def _source_sort_key(source: str) -> tuple[int, int]:
    """多遮挡来源的规范顺序：猫按编号升序在前，other 在最后。"""
    if source == "other":
        return (1, 0)
    match = re.fullmatch(r"cat_(\d+)", source)
    return (0, int(match.group(1)) if match else 10**9)


def _parse_occluder_token(
    value: Any,
    *,
    object_id: str,
    self_group_id: int | None,
    where: str,
    allow_terminal: bool,
) -> str | None:
    """解析单个遮挡来源：None(none) / 'unknown' / 'other' / 'cat_XX'。"""
    if isinstance(value, bool):
        raise ConversionError(f"{where}: occluded_by 不能为布尔值")
    if isinstance(value, int):
        if value < 0:
            raise ConversionError(f"{where}: occluded_by group_id 不能为负: {value}")
        if self_group_id is not None and value == self_group_id:
            raise ConversionError(f"{where}: occluded_by 不能指向自身 group_id={value}")
        source = f"cat_{value:02d}"
        if source == object_id and object_id != "unknown":
            raise ConversionError(f"{where}: occluded_by 不能指向自身 {source!r}")
        return source
    if not isinstance(value, str):
        raise ConversionError(f"{where}: occluded_by 格式不支持: {value!r}")
    text = value.strip()
    if not text:
        raise ConversionError(f"{where}: occluded_by 格式不支持空字符串")
    lowered = text.lower()
    if lowered in {"none", "null", "no"}:
        if not allow_terminal:
            raise ConversionError(
                f"{where}: occluded_by 的 none/null 不能与其它遮挡来源同时选择；无外部遮挡请单独使用 none（项目字段为 null）"
            )
        return None
    if lowered == "unknown":
        if not allow_terminal:
            raise ConversionError(
                f"{where}: occluded_by 的 unknown 不能与其它遮挡来源同时选择；仅来源未知时请单独使用 unknown"
            )
        return "unknown"
    if lowered == "other":
        return "other"
    if re.fullmatch(r"\d+", text):
        number = int(text)
        if self_group_id is not None and number == self_group_id:
            raise ConversionError(f"{where}: occluded_by 不能指向自身 group_id={number}")
        source = f"cat_{number:02d}"
        if source == object_id and object_id != "unknown":
            raise ConversionError(f"{where}: occluded_by 不能指向自身 {source!r}")
        return source
    if OBJECT_ID_RE.fullmatch(lowered):
        if lowered == object_id and object_id != "unknown":
            raise ConversionError(f"{where}: occluded_by 不能指向自身 {lowered!r}")
        return lowered
    raise ConversionError(f"{where}: occluded_by={value!r} 非法；应为 none/unknown/other/cat_XX/数字 group_id")


def _parse_occluded_by(
    value: Any,
    *,
    object_id: str,
    self_group_id: int | None,
    where: str,
    warnings: list[str],
) -> OccludedByValue:
    """解析 attributes/项目历史标量或多来源列表形式的 occluded_by。"""
    if value is None or (isinstance(value, str) and not value.strip()):
        warnings.append(f"{where}: occluded_by 未填写，置为 unknown（待人工补充）")
        return "unknown"
    if isinstance(value, list):
        if len(value) < 2:
            raise ConversionError(
                f"{where}: occluded_by 多遮挡来源列表至少需要 2 个不同来源；单一来源请使用字符串或 null，"
                f"实际为 {value!r}"
            )
        sources: list[str] = []
        for index, item in enumerate(value):
            item_where = f"{where}.occluded_by[{index}]"
            if item is None:
                raise ConversionError(f"{item_where}: null(none) 不能与其它遮挡来源同时选择；无外部遮挡请单独使用 null")
            token = _parse_occluder_token(
                item,
                object_id=object_id,
                self_group_id=self_group_id,
                where=item_where,
                allow_terminal=False,
            )
            assert token is not None and token != "unknown"
            if token in sources:
                raise ConversionError(f"{where}.occluded_by: 遮挡来源重复 {token!r}")
            sources.append(token)
        return sorted(sources, key=_source_sort_key)
    return _parse_occluder_token(
        value,
        object_id=object_id,
        self_group_id=self_group_id,
        where=where,
        allow_terminal=True,
    )


def _parse_occluded_by_flags(
    flag_values: dict[str, bool],
    *,
    object_id: str,
    where: str,
) -> tuple[bool, OccludedByValue]:
    """解析 Label Flags 的 occluded_by 组：支持多个真实外部来源，none/unknown 只能单独选择。"""
    selected = [key for key, active in flag_values.items() if active and key in OCCLUDED_BY_FLAG_VALUES]
    if not selected:
        return False, None
    terminal = [key for key in selected if key in OCCLUDED_BY_TERMINAL_FLAGS]
    source_keys = [key for key in selected if key in OCCLUDED_BY_SOURCE_FLAGS]
    if terminal and (len(terminal) > 1 or source_keys):
        names = ", ".join(sorted(selected))
        if len(terminal) > 1 and not source_keys:
            detail = "none 与 unknown 不能同时选择"
        else:
            detail = "none/unknown 不能与其它遮挡来源同时选择"
        raise ConversionError(f"{where}.flags: occluded_by 冲突：同时勾选了 [{names}]；{detail}")
    if terminal:
        key = terminal[0]
        return True, (None if key == "occluded_by_none" else "unknown")
    sources: list[str] = []
    for key in source_keys:
        source = OCCLUDED_BY_FLAG_VALUES[key]
        assert isinstance(source, str)
        if source == object_id and object_id != "unknown":
            raise ConversionError(f"{where}: occluded_by 不能指向自身 {source!r}（来自 shape.flags.{key}）")
        if source not in sources:
            sources.append(source)
    sources.sort(key=_source_sort_key)
    if len(sources) == 1:
        return True, sources[0]
    return True, sources


def _occluded_by_signature(value: OccludedByValue) -> tuple[str, tuple[str, ...]]:
    if value is None:
        return ("none", ())
    if value == "unknown":
        return ("unknown", ())
    if isinstance(value, list):
        return ("sources", tuple(sorted(value, key=_source_sort_key)))
    return ("sources", (value,))


def _parse_occlusion_level(value: Any, where: str) -> str | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str):
        raise ConversionError(f"{where}: occlusion_level 应为字符串，实际为 {value!r}")
    lowered = value.strip().lower()
    if lowered not in ALLOWED_OCCLUSION_LEVELS:
        raise ConversionError(f"{where}: occlusion_level={value!r} 非法，允许值: {list(ALLOWED_OCCLUSION_LEVELS)}")
    return lowered


def _occlusion_from_flag_name(name: str) -> str | None:
    lowered = name.strip().lower()
    for prefix in IMAGE_FLAG_PREFIXES:
        if lowered.startswith(prefix):
            value = lowered[len(prefix) :].strip()
            if value in OCCLUSION_VALUES:
                return value
    return None


def _is_missing_value(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _parse_shape_flags(shape: dict[str, Any], where: str) -> tuple[dict[str, bool], list[str]]:
    """解析 shape.flags：返回 (已识别的 Label Flags 布尔值, 其它启用 flags 名称)。"""
    flags = shape.get("flags")
    if flags is None:
        flags = {}
    if not isinstance(flags, dict):
        raise ConversionError(f"{where}: shape flags 应为对象或 null")
    recognized: dict[str, bool] = {}
    extra_active_flags: list[str] = []
    for key, value in flags.items():
        key_text = str(key).strip()
        if not key_text:
            continue
        lowered = key_text.lower()
        active = _truthy_flag(value)
        if lowered in LABEL_FLAG_KEYS:
            if lowered in recognized:
                raise ConversionError(f"{where}.flags: 同时包含重复标志 {lowered!r}")
            recognized[lowered] = active
        elif active:
            extra_active_flags.append(key_text)
    return recognized, extra_active_flags


def _select_flag_option(
    flag_values: dict[str, bool],
    mapping: dict[str, Any],
    *,
    group_name: str,
    where: str,
) -> tuple[str | None, Any]:
    """在同一个属性组里选出唯一启用的 flag；多选立即报错，未选返回 (None, None)。"""
    selected = [(key, mapping[key]) for key, active in flag_values.items() if active and key in mapping]
    if len(selected) > 1:
        names = ", ".join(sorted(key for key, _ in selected))
        raise ConversionError(f"{where}.flags: {group_name} 组同时勾选了多个选项 [{names}]；每组只允许选择一个选项")
    if not selected:
        return None, None
    return selected[0]


def _describe_shape_extra_notes(
    shape: dict[str, Any],
    *,
    where: str,
    object_id: str,
    shape_index: int,
    extra_attrs: dict[str, Any],
    extra_active_flags: list[str],
    warnings: list[str],
) -> list[str]:
    notes: list[str] = []
    prefix = f"[shape#{shape_index + 1} {object_id}]"
    description = shape.get("description")
    if description is not None and not isinstance(description, str):
        raise ConversionError(f"{where}: description 应为字符串或 null")
    if description and description.strip():
        _add_note(notes, f"{prefix} description: {description.strip()}")

    if shape.get("difficult") is True:
        _add_note(notes, f"{prefix} difficult=true")
    elif shape.get("difficult") not in (False, None):
        raise ConversionError(f"{where}: difficult 应为布尔值")

    if extra_active_flags:
        _add_note(notes, f"{prefix} flags: {', '.join(sorted(extra_active_flags))}")

    for key in sorted(extra_attrs):
        _add_note(notes, f"{prefix} attr {key}={_format_note_value(extra_attrs[key])}")
        warnings.append(f"{where}: 未映射的 shape 属性 {key!r} 已保留到 notes")
    return notes


def _convert_shape(
    shape: Any,
    *,
    width: int,
    height: int,
    shape_index: int,
    frame_prefix: str,
    warnings: list[str],
) -> tuple[dict[str, Any], list[str], str | None, list[str]]:
    where = f"{frame_prefix}.shapes[{shape_index}]"
    if not isinstance(shape, dict):
        raise ConversionError(f"{where} 应为对象")

    label = shape.get("label")
    if not isinstance(label, str) or label.strip().lower() != CAT_LABEL:
        raise ConversionError(f"{where}: 仅支持 label='cat'，实际为 {label!r}")
    _normalize_shape_review_status(shape, where)

    unfilled_fields: list[str] = []
    group_id = shape.get("group_id")
    if group_id is None:
        unfilled_fields.append("group_id")
    object_id = _group_id_to_object_id(group_id, where, warnings)
    self_group_id = group_id if isinstance(group_id, int) and not isinstance(group_id, bool) else None
    bbox = _parse_bbox(shape, width=width, height=height, where=where)
    flag_values, extra_active_flags = _parse_shape_flags(shape, where)

    attributes = shape.get("attributes")
    if attributes is None:
        attributes = {}
    if not isinstance(attributes, dict):
        raise ConversionError(f"{where}: attributes 应为对象或 null")
    lower_values: dict[str, Any] = {}
    extra_attrs: dict[str, Any] = {}
    for key, value in attributes.items():
        key_text = str(key).strip()
        lowered = key_text.lower()
        if lowered in SUPPORTED_ATTRIBUTE_KEYS:
            if lowered in lower_values:
                raise ConversionError(f"{where}: attributes 同时包含重复键 {lowered!r}")
            lower_values[lowered] = value
        elif key_text:
            extra_attrs[key_text] = value

    # --- visibility：attributes 与 Label Flags 是两个兼容来源 ---
    attr_visibility: str | None = None
    if "visibility" in lower_values and not _is_missing_value(lower_values["visibility"]):
        attr_visibility = _parse_visibility(lower_values["visibility"], where, [])
    flag_visibility_key, flag_visibility_value = _select_flag_option(
        flag_values,
        VISIBILITY_FLAG_VALUES,
        group_name="visibility",
        where=where,
    )
    if attr_visibility is not None and flag_visibility_key is not None:
        if attr_visibility != flag_visibility_value:
            raise ConversionError(
                f"{where}: visibility 冲突：attributes.visibility={attr_visibility!r} 与 "
                f"shape.flags.{flag_visibility_key}=true（{flag_visibility_value!r}）不一致"
            )
        visibility = attr_visibility
    elif attr_visibility is not None:
        visibility = attr_visibility
    elif flag_visibility_key is not None:
        visibility = flag_visibility_value
    else:
        visibility = "unknown"
        unfilled_fields.append("visibility")
        warnings.append(f"{where}: visibility 未填写，置为 unknown（待人工补充；使用 Label Flags 时请勾选一项）")

    # --- occluded_by：attributes 与 Label Flags 是两个兼容来源，均支持多外部遮挡来源 ---
    attr_occluded_by_present = "occluded_by" in lower_values and not _is_missing_value(lower_values["occluded_by"])
    attr_occluded_by: OccludedByValue = None
    if attr_occluded_by_present:
        attr_occluded_by = _parse_occluded_by(
            lower_values["occluded_by"],
            object_id=object_id,
            self_group_id=self_group_id,
            where=where,
            warnings=[],
        )
    flag_occluded_present, flag_occluded_value = _parse_occluded_by_flags(
        flag_values,
        object_id=object_id,
        where=where,
    )
    if attr_occluded_by_present and flag_occluded_present:
        if _occluded_by_signature(attr_occluded_by) != _occluded_by_signature(flag_occluded_value):
            selected_keys = sorted(
                key for key, active in flag_values.items() if active and key in OCCLUDED_BY_FLAG_VALUES
            )
            raise ConversionError(
                f"{where}: occluded_by 冲突：attributes.occluded_by={attr_occluded_by!r} 与 "
                f"shape.flags 勾选 {selected_keys}（映射为 {flag_occluded_value!r}）不一致"
            )
        occluded_by = attr_occluded_by
    elif attr_occluded_by_present:
        occluded_by = attr_occluded_by
    elif flag_occluded_present:
        occluded_by = flag_occluded_value
    else:
        occluded_by = "unknown"
        unfilled_fields.append("occluded_by")
        warnings.append(f"{where}: occluded_by 未填写，置为 unknown（待人工补充；使用 Label Flags 时请勾选一项）")

    shape_occlusion_level = _parse_occlusion_level(
        lower_values.get("occlusion_level"), f"{where}.attributes.occlusion_level"
    )

    obj = {
        "object_id": object_id,
        "bbox": bbox,
        "visibility": visibility,
        "occluded_by": occluded_by,
    }
    notes = _describe_shape_extra_notes(
        shape,
        where=where,
        object_id=object_id,
        shape_index=shape_index,
        extra_attrs=extra_attrs,
        extra_active_flags=extra_active_flags,
        warnings=warnings,
    )
    return obj, notes, shape_occlusion_level, unfilled_fields


def _convert_native_frame(
    native: Any,
    *,
    metadata: dict[str, Any],
    frame_meta: dict[str, Any],
    annotator: str,
    warnings: list[str],
    unfilled_objects: list[dict[str, Any]] | None = None,
    unfilled_frame_fields: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], int]:
    frame_index = frame_meta["frame_index"]
    frame_prefix = f"frame_index={frame_index}"
    if not isinstance(native, dict):
        raise ConversionError(f"{frame_prefix}: 原生标注根节点应为对象")

    image_path = native.get("imagePath")
    expected_filename = frame_meta["filename"]
    if not isinstance(image_path, str) or not image_path:
        raise ConversionError(f"{frame_prefix}: 原生标注缺少 imagePath")
    if Path(image_path).name != expected_filename:
        raise ConversionError(
            f"{frame_prefix}: imagePath={image_path!r} 与元数据 filename={expected_filename!r} 不一致"
        )

    width, height = int(metadata["width"]), int(metadata["height"])
    native_width, native_height = native.get("imageWidth"), native.get("imageHeight")
    if not isinstance(native_width, int) or isinstance(native_width, bool) or native_width != width:
        raise ConversionError(f"{frame_prefix}: imageWidth={native_width!r} 与元数据 width={width} 不一致")
    if not isinstance(native_height, int) or isinstance(native_height, bool) or native_height != height:
        raise ConversionError(f"{frame_prefix}: imageHeight={native_height!r} 与元数据 height={height} 不一致")

    shapes = native.get("shapes")
    if shapes is None:
        shapes = []
    if not isinstance(shapes, list):
        raise ConversionError(f"{frame_prefix}: shapes 应为列表")

    notes: list[str] = []
    image_description = native.get("description")
    if image_description is not None and not isinstance(image_description, str):
        raise ConversionError(f"{frame_prefix}: 顶层 description 应为字符串或 null")
    if image_description and image_description.strip():
        _add_note(notes, f"[image] description: {image_description.strip()}")

    image_flags = native.get("flags")
    if image_flags is None:
        image_flags = {}
    if not isinstance(image_flags, dict):
        raise ConversionError(f"{frame_prefix}: 顶层 flags 应为对象或 null")
    active_occlusion_flags: set[str] = set()
    other_active_flags: list[str] = []
    for key, value in image_flags.items():
        if not _truthy_flag(value):
            continue
        value_from_flag = _occlusion_from_flag_name(str(key))
        if value_from_flag is not None:
            active_occlusion_flags.add(value_from_flag)
        else:
            other_active_flags.append(str(key))
    if len(active_occlusion_flags) > 1:
        raise ConversionError(
            f"{frame_prefix}: 同时启用了多个遮挡等级 flag {sorted(active_occlusion_flags)}，无法确定唯一 occlusion_level"
        )
    if other_active_flags:
        _add_note(notes, f"[image] flags: {', '.join(sorted(other_active_flags))}")

    objects: list[dict[str, Any]] = []
    shape_occlusion_values: set[str] = set()
    for shape_index, shape in enumerate(shapes):
        obj, shape_notes, shape_occlusion, missing_fields = _convert_shape(
            shape,
            width=width,
            height=height,
            shape_index=shape_index,
            frame_prefix=frame_prefix,
            warnings=warnings,
        )
        objects.append(obj)
        notes.extend(shape_notes)
        if shape_occlusion is not None:
            shape_occlusion_values.add(shape_occlusion)
        if missing_fields and unfilled_objects is not None:
            unfilled_objects.append(
                {
                    "frame_index": frame_index,
                    "shape_index": shape_index,
                    "fields": list(missing_fields),
                }
            )

    frame_object_ids = {obj["object_id"] for obj in objects if obj["object_id"] != "unknown"}
    for object_index, obj in enumerate(objects):
        occluded_by = obj["occluded_by"]
        if isinstance(occluded_by, list):
            references = list(occluded_by)
        elif isinstance(occluded_by, str):
            references = [occluded_by]
        else:
            references = []
        for reference in references:
            if reference == obj["object_id"] and obj["object_id"] != "unknown":
                raise ConversionError(f"{frame_prefix}.objects[{object_index}]: occluded_by 不能指向自身 {reference!r}")
            if OBJECT_ID_RE.fullmatch(reference) and reference not in frame_object_ids:
                if isinstance(occluded_by, list):
                    label = f"occluded_by 中的来源 {reference!r}"
                else:
                    label = f"occluded_by={reference!r}"
                raise ConversionError(
                    f"{frame_prefix}.objects[{object_index}]: {label} "
                    "未在本帧其他已标注对象中出现；请改为本帧存在的 object_id，或使用 'other'/'unknown'"
                )

    if len(shape_occlusion_values) > 1:
        raise ConversionError(
            f"{frame_prefix}: 各 shape 的 occlusion_level 不一致 {sorted(shape_occlusion_values)}；"
            "请使用 image flag 或统一所有 shape 的该属性"
        )
    flag_occlusion = next(iter(active_occlusion_flags)) if active_occlusion_flags else None
    shape_occlusion = next(iter(shape_occlusion_values)) if shape_occlusion_values else None
    if flag_occlusion is not None and shape_occlusion is not None and flag_occlusion != shape_occlusion:
        raise ConversionError(
            f"{frame_prefix}: image flag 的 occlusion_level={flag_occlusion!r} 与 shape 属性 "
            f"occlusion_level={shape_occlusion!r} 不一致，无法确定帧级等级"
        )
    occlusion_level = flag_occlusion or shape_occlusion or "unknown"
    if flag_occlusion is None and shape_occlusion is None:
        warnings.append(f"{frame_prefix}: occlusion_level 未填写，置为 unknown（待人工补充）")
        if unfilled_frame_fields is not None:
            unfilled_frame_fields.append({"frame_index": frame_index, "fields": ["occlusion_level"]})

    checked = native.get("checked", False)
    review_status = _normalize_review_status(checked, frame_prefix)

    frame = {
        "video": metadata["video"],
        "frame_index": frame_index,
        "timestamp_ms": frame_meta["timestamp_ms"],
        "image_filename": expected_filename,
        "visible_cat_count": len(objects),
        "occlusion_level": occlusion_level,
        "objects": objects,
        "annotator": annotator,
        "review_status": review_status,
        "notes": " ; ".join(notes),
    }
    return frame, len(objects)


def _blank_frame(metadata: dict[str, Any], frame_meta: dict[str, Any]) -> dict[str, Any]:
    return {
        "video": metadata["video"],
        "frame_index": frame_meta["frame_index"],
        "timestamp_ms": frame_meta["timestamp_ms"],
        "image_filename": frame_meta["filename"],
        "visible_cat_count": None,
        "occlusion_level": "unknown",
        "objects": [],
        "annotator": "",
        "review_status": "pending",
        "notes": "",
    }


def convert_native_annotations(
    annotations_dir: str | Path,
    metadata_path: str | Path,
    *,
    annotator: str,
    allow_missing_native: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """读取原生目录与元数据，返回 (项目标注文档, 转换报告)；不写文件。"""
    if not isinstance(annotator, str) or not annotator.strip():
        raise ConversionError("--annotator 必填且不能为空（用于人工标注的 annotator 字段，不会自动猜测）")
    annotator = annotator.strip()

    annotations_dir = Path(annotations_dir)
    metadata_path = Path(metadata_path)
    if not annotations_dir.is_dir():
        raise ConversionError(f"原生标注目录不存在: {annotations_dir}")
    if not metadata_path.is_file():
        raise ConversionError(f"元数据文件不存在: {metadata_path}")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConversionError(f"元数据 JSON 解析失败: {metadata_path}: {exc}") from exc
    if not isinstance(metadata, dict) or metadata.get("schema_version") != "1.0":
        raise ConversionError(f"元数据格式不支持（需要 schema_version=1.0 的抽帧元数据）: {metadata_path}")
    frames_meta = metadata.get("frames")
    if not isinstance(frames_meta, list) or not frames_meta:
        raise ConversionError(f"元数据 frames 缺失或为空: {metadata_path}")

    native_files: dict[str, Path] = {}
    for path in sorted(annotations_dir.glob("*.json")):
        if path.stem in native_files:
            raise ConversionError(f"原生标注目录存在重复 stem 文件: {path}")
        native_files[path.stem] = path

    warnings: list[str] = []
    expected_stems = {
        Path(item["filename"]).stem for item in frames_meta if isinstance(item, dict) and "filename" in item
    }
    extra_native = sorted(stem for stem in native_files if stem not in expected_stems)
    if extra_native:
        warnings.append(f"原生目录存在未匹配元数据候选帧的 JSON，已忽略: {extra_native}")

    out_frames: list[dict[str, Any]] = []
    missing_native: list[str] = []
    native_converted = 0
    blank_preserved = 0
    total_objects = 0
    unfilled_objects: list[dict[str, Any]] = []
    unfilled_frame_fields: list[dict[str, Any]] = []
    occlusion_counts: dict[str, int] = {}
    review_counts: dict[str, int] = {}
    native_versions: set[str] = set()
    unknown_visibility_frames: list[int] = []
    unknown_occluded_by_frames: list[int] = []
    unknown_occlusion_frames: list[int] = []

    for frame_meta in frames_meta:
        if not isinstance(frame_meta, dict) or not all(
            k in frame_meta for k in ("frame_index", "timestamp_ms", "filename")
        ):
            raise ConversionError("元数据 frames 条目缺少 frame_index/timestamp_ms/filename")
        stem = Path(frame_meta["filename"]).stem
        native_path = native_files.get(stem)
        if native_path is None:
            missing_native.append(str(frame_meta["filename"]))
            if allow_missing_native:
                out_frames.append(_blank_frame(metadata, frame_meta))
                blank_preserved += 1
            continue
        try:
            native = json.loads(native_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConversionError(f"原生标注 JSON 解析失败: {native_path}: {exc}") from exc
        if isinstance(native, dict) and isinstance(native.get("version"), str) and native["version"].strip():
            native_versions.add(native["version"].strip())
        frame, object_count = _convert_native_frame(
            native,
            metadata=metadata,
            frame_meta=frame_meta,
            annotator=annotator,
            warnings=warnings,
            unfilled_objects=unfilled_objects,
            unfilled_frame_fields=unfilled_frame_fields,
        )
        out_frames.append(frame)
        native_converted += 1
        total_objects += object_count
        occlusion_counts[frame["occlusion_level"]] = occlusion_counts.get(frame["occlusion_level"], 0) + 1
        review_counts[frame["review_status"]] = review_counts.get(frame["review_status"], 0) + 1
        if any(obj["visibility"] == "unknown" for obj in frame["objects"]):
            unknown_visibility_frames.append(frame["frame_index"])
        if any(obj["occluded_by"] == "unknown" for obj in frame["objects"]):
            unknown_occluded_by_frames.append(frame["frame_index"])
        if frame["occlusion_level"] == "unknown":
            unknown_occlusion_frames.append(frame["frame_index"])

    if unknown_visibility_frames:
        warnings.append(
            f"仍有 {len(unknown_visibility_frames)} 帧存在 visibility=unknown 的对象（待人工补充）: {unknown_visibility_frames[:10]}"
        )
    if unknown_occluded_by_frames:
        warnings.append(
            f"仍有 {len(unknown_occluded_by_frames)} 帧存在 occluded_by=unknown 的对象（待人工补充）: {unknown_occluded_by_frames[:10]}"
        )
    if unknown_occlusion_frames:
        warnings.append(
            f"仍有 {len(unknown_occlusion_frames)} 帧 occlusion_level=unknown（待人工补充）: {unknown_occlusion_frames[:10]}"
        )

    if missing_native and not allow_missing_native:
        preview = missing_native[:10]
        raise ConversionError(
            f"缺少 {len(missing_native)} 个候选帧的原生标注 JSON（例如 {preview}）。"
            "请先完成 X-AnyLabeling 标注并保存；若只是单帧试点/进行中标注，可使用 --allow-missing-native "
            "将缺失帧保留为空白待补充状态。"
        )

    annotation = {
        "schema_version": "1.0",
        "video": metadata["video"],
        "video_key": metadata.get("video_key", metadata_path.stem),
        "frames": out_frames,
        "unfilled_fields": unfilled_objects,
        "unfilled_frame_fields": unfilled_frame_fields,
    }
    validation = validate_annotations(annotation, metadata)
    if not validation.ok:
        raise ConversionError("转换结果未通过现有标注校验器:\n" + "\n".join(validation.errors))

    report = {
        "video": metadata["video"],
        "native_versions": sorted(native_versions),
        "frames_total": len(frames_meta),
        "native_frames_converted": native_converted,
        "blank_frames_preserved": blank_preserved,
        "objects_converted": total_objects,
        "occlusion_level_counts": dict(sorted(occlusion_counts.items())),
        "review_status_counts": dict(sorted(review_counts.items())),
        "validation_status": validation.status,
        "validation_warnings": list(validation.warnings),
        "warnings": warnings,
    }
    return annotation, report


def default_output_path(metadata_path: Path) -> Path:
    if metadata_path.parent.name == "metadata":
        return metadata_path.parent.parent / "converted_annotations" / f"{metadata_path.stem}.json"
    return metadata_path.parent / "converted_annotations" / f"{metadata_path.stem}.json"


def _ensure_safe_output_path(output_path: Path, *, annotations_dir: Path, metadata_path: Path) -> None:
    """拒绝覆盖已有文件，也拒绝把转换结果写进原生图片目录或正式空白模板目录。"""
    resolved_output = output_path.resolve()
    if resolved_output.exists():
        raise ConversionError(f"输出文件已存在，拒绝覆盖: {output_path}")

    native_dir = annotations_dir.resolve()
    if resolved_output == native_dir or native_dir in resolved_output.parents:
        raise ConversionError(f"输出路径不能位于 X-AnyLabeling 原生标注目录内: {output_path}")

    if metadata_path.parent.name == "metadata":
        template_dir = (metadata_path.parent.parent / "annotations").resolve()
        if resolved_output == template_dir or template_dir in resolved_output.parents:
            raise ConversionError(f"输出路径不能指向正式空白模板目录 annotations/: {output_path}")


def _write_json_exclusive(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="把 X-AnyLabeling 原生矩形标注 JSON 转换为 Stage B1 项目人工标注格式（不覆盖已有文件）"
    )
    parser.add_argument("--annotations-dir", required=True, help="X-AnyLabeling 原生 JSON 所在目录（与图片同目录）")
    parser.add_argument("--metadata", required=True, help="对应 metadata/<key>.json 路径")
    parser.add_argument("--annotator", required=True, help="人工标注者标识（必填，不接受猜测/自动生成）")
    parser.add_argument(
        "--output",
        default=None,
        help="输出项目标注 JSON 路径（必须不存在；默认写到 metadata 上一级的 converted_annotations/<key>.json）",
    )
    parser.add_argument(
        "--allow-missing-native",
        action="store_true",
        help="仅用于单帧试点/进行中：缺失原生标注的候选帧保留为空白待补充状态",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    metadata_path = Path(args.metadata)
    output_path = Path(args.output) if args.output else default_output_path(metadata_path)
    try:
        _ensure_safe_output_path(
            output_path,
            annotations_dir=Path(args.annotations_dir),
            metadata_path=metadata_path,
        )
        annotation, report = convert_native_annotations(
            args.annotations_dir,
            metadata_path,
            annotator=args.annotator,
            allow_missing_native=args.allow_missing_native,
        )
        _write_json_exclusive(output_path, annotation)
    except (ConversionError, OSError, ValueError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2

    payload = {"output": str(output_path), **report}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
