"""Stage B1.3：用正式 YOLO26n best.pt 为选定的候选帧生成 X-AnyLabeling 原生预标注 JSON。

定位：只做“AI 候选框预填”，不是人工真值，也不猜测身份/遮挡关系。

- 复用现有 `app.detector.Detector.detect_cats()`（Ultralytics `YOLO.predict`，仅检测，不启用 ByteTrack）；
- 读取正式 `configs/tracking.yaml`（只读），强制校验官方配置/权重哈希与 `conf=0.35` 不变；
- 模型输出 -> X-AnyLabeling v4.3.5 原生 JSON：
    - 每只猫 `label="cat"`、`shape_type="rectangle"`、原始图像分辨率 4 点坐标、`score=置信度`；
    - `group_id=null`（不把 ByteTrack ID 当人工身份，也不自动猜身份）；
    - shape Label Flags（visibility/occluded_by）全部为 false、attributes 为空；
    - 图片级 occlusion_* flags 全部为 false、顶层 `checked=false`、shape `review_status="pending"`；
    - 因此所有 AI 预测在转换/校验时仍是 unknown / pending，必须人工复核；
- 不覆盖已有输出目录；不写入 `outputs/occlusion_study/` 正式候选/模板/试标目录；
- 把原始候选 PNG 复制到独立输出目录（字节不变、保持原始分辨率），并生成 manifest 记录来源哈希、
  模型/配置哈希、参数与每条预测框，便于追溯。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

import cv2

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from app.detector import Detector  # noqa: E402
from app.tracking_main import DEFAULT_CONFIG_PATH, TrackingConfig, load_tracking_config  # noqa: E402

OCCLUSION_STUDY_DIR = AI_SERVICE_ROOT / "outputs" / "occlusion_study"
OFFICIAL_CONF = 0.35
OFFICIAL_CONFIG_SHA256 = "04d73ad46b7627b02a8ab82c390041ae3c19101ecc019696461825ddbcc41846"
OFFICIAL_WEIGHT_SHA256 = "86c02f106be86ed2eb5f153d257c0efa214fbe3935eda1af655da6b6e34bdf56"
NATIVE_VERSION = "4.3.5"

IMAGE_FLAG_KEYS = (
    "occlusion_none",
    "occlusion_low",
    "occlusion_medium",
    "occlusion_high",
    "occlusion_unknown",
)
LABEL_FLAG_KEYS = (
    "visibility_visible",
    "visibility_partial",
    "visibility_heavy",
    "visibility_unknown",
    "occluded_by_none",
    "occluded_by_cat_01",
    "occluded_by_cat_02",
    "occluded_by_cat_03",
    "occluded_by_cat_04",
    "occluded_by_cat_05",
    "occluded_by_cat_06",
    "occluded_by_cat_07",
    "occluded_by_cat_08",
    "occluded_by_other",
    "occluded_by_unknown",
)


class PreannotationError(ValueError):
    """预标注输入/输出不满足保护规则。"""


@dataclass(frozen=True)
class SelectedFrame:
    video_key: str
    video: str
    frame_index: int
    timestamp_ms: int
    filename: str
    width: int
    height: int
    source_image_path: Path
    source_sha256: str
    metadata_path: Path


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_exclusive(path: Path, payload: Any) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def parse_selection(spec: str) -> list[tuple[str, int]]:
    """解析 'video_key:frame_index,...'（",,," 分隔，帧号 1-based），拒绝空项/重复项。"""
    if not isinstance(spec, str) or not spec.strip():
        raise PreannotationError("--selection 不能为空；示例：Multiple_cats:88,partially_blocked:55")
    result: list[tuple[str, int]] = []
    for raw in spec.split(","):
        text = raw.strip()
        if not text:
            raise PreannotationError(f"--selection 存在空项: {spec!r}")
        if ":" not in text:
            raise PreannotationError(f"--selection 项必须为 video_key:frame_index，实际为 {text!r}")
        key, frame_text = text.split(":", 1)
        key = key.strip()
        frame_text = frame_text.strip()
        if not key or not frame_text.isdigit():
            raise PreannotationError(f"--selection 项非法: {text!r}")
        frame_index = int(frame_text)
        if frame_index < 1:
            raise PreannotationError(f"--selection 帧号必须 >=1: {text!r}")
        item = (key, frame_index)
        if item in result:
            raise PreannotationError(f"--selection 存在重复项: {key}:{frame_index}")
        result.append(item)
    return result


def load_selected_frames(
    selection: Sequence[tuple[str, int]],
    *,
    study_root: Path = OCCLUSION_STUDY_DIR,
) -> list[SelectedFrame]:
    """按抽帧元数据解析选中候选帧，并核对源图片 SHA256（不修改任何候选文件）。"""
    frames: list[SelectedFrame] = []
    metadata_cache: dict[str, dict[str, Any]] = {}
    for video_key, frame_index in selection:
        if video_key not in metadata_cache:
            metadata_path = study_root / "metadata" / f"{video_key}.json"
            if not metadata_path.is_file():
                raise PreannotationError(f"元数据文件不存在: {metadata_path}")
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise PreannotationError(f"元数据 JSON 解析失败: {metadata_path}: {exc}") from exc
            if not isinstance(metadata, dict) or metadata.get("schema_version") != "1.0":
                raise PreannotationError(f"元数据格式不支持（需要 schema_version=1.0）: {metadata_path}")
            metadata_cache[video_key] = metadata
        metadata = metadata_cache[video_key]
        meta_frames = metadata.get("frames")
        if not isinstance(meta_frames, list) or not meta_frames:
            raise PreannotationError(f"元数据 frames 缺失或为空: {metadata_path}")
        match = next(
            (item for item in meta_frames if isinstance(item, dict) and item.get("frame_index") == frame_index),
            None,
        )
        if match is None:
            raise PreannotationError(f"候选帧不存在: {video_key}:{frame_index}")
        extraction = metadata.get("extraction")
        output_dir_raw = extraction.get("output_dir") if isinstance(extraction, dict) else None
        image_dir = (
            Path(output_dir_raw)
            if isinstance(output_dir_raw, str) and output_dir_raw
            else study_root / "extracted_frames" / video_key
        )
        filename = match.get("filename")
        if not isinstance(filename, str) or not filename:
            raise PreannotationError(f"元数据帧缺少 filename: {video_key}:{frame_index}")
        image_path = image_dir / filename
        if not image_path.is_file():
            raise PreannotationError(f"源候选图片不存在: {image_path}")
        expected_sha = match.get("sha256")
        actual_sha = _sha256_file(image_path)
        if not isinstance(expected_sha, str) or actual_sha != expected_sha:
            raise PreannotationError(
                f"源候选图片 SHA256 与元数据不一致: {image_path}（元数据={expected_sha!r}，实际={actual_sha}）"
            )
        width, height = metadata.get("width"), metadata.get("height")
        if not isinstance(width, int) or not isinstance(height, int) or width <= 0 or height <= 0:
            raise PreannotationError(f"元数据宽高非法: {video_key}")
        if match.get("width") != width or match.get("height") != height:
            raise PreannotationError(f"帧宽高与元数据不一致: {video_key}:{frame_index}")
        frames.append(
            SelectedFrame(
                video_key=video_key,
                video=str(metadata.get("video", "")),
                frame_index=frame_index,
                timestamp_ms=int(match["timestamp_ms"]),
                filename=filename,
                width=width,
                height=height,
                source_image_path=image_path,
                source_sha256=actual_sha,
                metadata_path=study_root / "metadata" / f"{video_key}.json",
            )
        )
    return frames


def verify_official_model(config: TrackingConfig, config_path: Path) -> None:
    """强制使用正式 conf=0.35、正式 tracking.yaml 与正式 best.pt，防止误用其它权重/参数。"""
    if abs(float(config.conf) - OFFICIAL_CONF) > 1e-9:
        raise PreannotationError(f"仅允许正式 conf={OFFICIAL_CONF}，当前配置 conf={config.conf}（拒绝修改正式阈值）")
    config_path = Path(config_path)
    if not config_path.is_file():
        raise PreannotationError(f"配置文件不存在: {config_path}")
    if _sha256_file(config_path) != OFFICIAL_CONFIG_SHA256:
        raise PreannotationError(f"tracking.yaml 哈希与正式版本不一致，拒绝用于预标注: {config_path}")
    weights = Path(config.model_path)
    if not weights.is_file():
        raise PreannotationError(f"正式权重不存在: {weights}")
    digest = _sha256_file(weights)
    if digest != OFFICIAL_WEIGHT_SHA256:
        raise PreannotationError(f"权重 SHA256 与正式 best.pt 不一致，拒绝用于预标注: {weights}（实际={digest}）")


def _ensure_safe_output_dir(output_dir: Path, *, study_root: Path = OCCLUSION_STUDY_DIR) -> None:
    resolved = output_dir.resolve()
    if resolved.exists():
        raise PreannotationError(f"输出目录已存在，拒绝覆盖: {output_dir}")
    study_resolved = study_root.resolve()
    if resolved == study_resolved or study_resolved in resolved.parents:
        raise PreannotationError(f"输出目录不能位于 B1 occlusion_study 目录内: {output_dir}")


def _clamp_box(bbox: Sequence[float], *, width: int, height: int) -> tuple[float, float, float, float] | None:
    if len(bbox) != 4 or not all(
        isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in bbox
    ):
        return None
    x1, y1, x2, y2 = (float(v) for v in bbox)
    x1 = max(0.0, min(float(width), x1))
    y1 = max(0.0, min(float(height), y1))
    x2 = max(0.0, min(float(width), x2))
    y2 = max(0.0, min(float(height), y2))
    x1, y1, x2, y2 = (round(v, 4) for v in (x1, y1, x2, y2))
    if x1 >= x2 or y1 >= y2:
        return None
    return x1, y1, x2, y2


def _shape_from_detection(det: Any, *, width: int, height: int) -> dict[str, Any] | None:
    bbox = getattr(det, "bbox", None)
    confidence = getattr(det, "confidence", None)
    if bbox is None or confidence is None:
        return None
    if not isinstance(confidence, (int, float)) or isinstance(confidence, bool) or not math.isfinite(float(confidence)):
        return None
    clamped = _clamp_box(bbox, width=width, height=height)
    if clamped is None:
        return None
    x1, y1, x2, y2 = clamped
    score = round(float(confidence), 6)
    return {
        "review_status": "pending",
        "label": "cat",
        "score": score,
        "points": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
        "group_id": None,
        "description": "",
        "difficult": False,
        "shape_type": "rectangle",
        "flags": {key: False for key in LABEL_FLAG_KEYS},
        "attributes": {},
        "kie_linking": [],
    }


def build_native_payload(
    image_filename: str,
    *,
    width: int,
    height: int,
    detections: Sequence[Any],
) -> dict[str, Any]:
    """把模型检测结果转换为 X-AnyLabeling v4.3.5 原生 JSON（全部待人工确认）。"""
    shapes: list[dict[str, Any]] = []
    for det in detections:
        shape = _shape_from_detection(det, width=width, height=height)
        if shape is not None:
            shapes.append(shape)
    return {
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


def _detection_manifest_entries(payload: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for index, shape in enumerate(payload["shapes"]):
        x1, y1 = shape["points"][0]
        x2, y2 = shape["points"][2]
        entries.append(
            {
                "index": index,
                "label": shape["label"],
                "score": shape["score"],
                "bbox_xyxy": [x1, y1, x2, y2],
                "bbox_xywh": [round(x2 - x1, 4), round(y2 - y1, 4)],
                "pending_manual_review": True,
            }
        )
    return entries


def generate_preannotations(
    frames: Sequence[SelectedFrame],
    output_dir: Path,
    predict_fn: Callable[[Any], Sequence[Any]],
    *,
    model_info: dict[str, Any],
    study_root: Path = OCCLUSION_STUDY_DIR,
) -> dict[str, Any]:
    """复制原图、调用 predictor、写出原生 JSON 与 manifest。

    predict_fn 在生产路径为 `Detector.detect_cats`（无跟踪 ID）；测试可注入假 predictor。
    """
    if not frames:
        raise PreannotationError("没有选中任何候选帧")
    _ensure_safe_output_dir(output_dir, study_root=study_root)
    output_dir.mkdir(parents=True, exist_ok=False)
    images_dir = output_dir / "images"
    images_dir.mkdir()
    warnings: list[str] = []
    manifest_images: list[dict[str, Any]] = []
    try:
        for order, frame in enumerate(frames, start=1):
            dst_image = images_dir / frame.filename
            if dst_image.exists():
                raise PreannotationError(f"输出图片已存在，拒绝覆盖: {dst_image}")
            shutil.copy2(frame.source_image_path, dst_image)
            copied_sha = _sha256_file(dst_image)
            if copied_sha != frame.source_sha256:
                raise PreannotationError(f"复制后图片 SHA256 不一致: {dst_image}")
            image = cv2.imread(str(dst_image), cv2.IMREAD_COLOR)
            if image is None:
                raise PreannotationError(f"无法解码复制后的图片: {dst_image}")
            height, width = image.shape[:2]
            if (width, height) != (frame.width, frame.height):
                raise PreannotationError(
                    f"图片分辨率与元数据不一致: {dst_image}（实际 {width}x{height}，元数据 {frame.width}x{frame.height}）"
                )

            raw_detections = list(predict_fn(image))
            payload = build_native_payload(frame.filename, width=width, height=height, detections=raw_detections)
            if len(payload["shapes"]) != len(raw_detections):
                warnings.append(
                    f"{frame.video_key}:{frame.frame_index}: 模型返回 {len(raw_detections)} 个框，"
                    f"{len(raw_detections) - len(payload['shapes'])} 个退化/非法框未写入原生 JSON"
                )
            native_path = images_dir / f"{Path(frame.filename).stem}.json"
            _write_json_exclusive(native_path, payload)
            native_sha = _sha256_file(native_path)
            detections_manifest = _detection_manifest_entries(payload)
            manifest_images.append(
                {
                    "order": order,
                    "video_key": frame.video_key,
                    "video": frame.video,
                    "frame_index": frame.frame_index,
                    "timestamp_ms": frame.timestamp_ms,
                    "width": width,
                    "height": height,
                    "source_image_path": str(frame.source_image_path),
                    "source_image_sha256": frame.source_sha256,
                    "source_metadata_path": str(frame.metadata_path),
                    "copied_image_filename": frame.filename,
                    "copied_image_sha256": copied_sha,
                    "native_json_filename": native_path.name,
                    "native_json_sha256": native_sha,
                    "raw_detection_count": len(raw_detections),
                    "detection_count": len(payload["shapes"]),
                    "detections": detections_manifest,
                    "note": "AI 预标注候选框；group_id=null、visibility/occluded_by/occlusion_level 全未填写、checked=false，全部待人工确认",
                }
            )

        manifest = {
            "schema_version": "1.0",
            "stage": "B1.3",
            "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tool": "scripts/preannotate_occlusion_frames.py",
            "purpose": "以正式 YOLO26n best.pt 生成 X-AnyLabeling 原生预标注 JSON；仅辅助人工标注，不是真值",
            "not_ground_truth": True,
            "model": model_info,
            "native_format": {
                "target": "X-AnyLabeling v4.3.5",
                "all_shapes_pending": True,
                "group_id_strategy": "null（不自动猜测身份，不使用 ByteTrack ID）",
                "label_flags_all_false": True,
                "image_flags_all_false": True,
                "checked": False,
                "shape_review_status": "pending",
            },
            "images": manifest_images,
            "warnings": warnings,
        }
        manifest_path = output_dir / "preannotation_manifest.json"
        _write_json_exclusive(manifest_path, manifest)
        return manifest
    except Exception:
        shutil.rmtree(output_dir, ignore_errors=True)
        raise


def _model_info_from_detector(
    detector: Detector,
    model: Any,
    *,
    config_path: Path,
    config: TrackingConfig,
) -> dict[str, Any]:
    names_raw = getattr(model, "names", None)
    names: dict[str, str] = {}
    if isinstance(names_raw, dict):
        names = {str(k): str(v) for k, v in names_raw.items()}
    elif isinstance(names_raw, (list, tuple)):
        names = {str(i): str(v) for i, v in enumerate(names_raw)}
    return {
        "weights_path": str(config.model_path),
        "weights_sha256": _sha256_file(Path(config.model_path)),
        "task": str(getattr(model, "task", "")) or None,
        "names": names,
        "tracking_config_path": str(Path(config_path).resolve()),
        "tracking_config_sha256": _sha256_file(Path(config_path)),
        "device": detector.device,
        "conf": detector.conf,
        "iou": detector.iou,
        "imgsz": detector.imgsz,
        "classes": list(detector.classes),
        "max_det": detector.max_det,
        "min_box_px": detector.min_box_px,
        "tracking_enabled": False,
        "note": "仅调用 Detector.detect_cats()（YOLO.predict），未启动 ByteTrack / 未生成 track_id",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stage B1.3：用正式 YOLO26n best.pt 为选定候选帧生成 X-AnyLabeling 原生预标注 JSON（待人工确认）"
    )
    parser.add_argument(
        "--config", default=str(DEFAULT_CONFIG_PATH), help="正式 tracking.yaml 路径（只读，必须为官方 conf=0.35 配置）"
    )
    parser.add_argument(
        "--selection",
        required=True,
        help="逗号分隔的候选帧列表，格式 video_key:frame_index，例如 Multiple_cats:88,eating:249",
    )
    parser.add_argument(
        "--output-dir", required=True, help="独立输出目录（必须不存在；禁止位于 outputs/occlusion_study 内）"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    output_dir = Path(args.output_dir)
    try:
        config_path = Path(args.config)
        config = load_tracking_config(config_path)
        verify_official_model(config, config_path)
        selection = parse_selection(args.selection)
        selected_frames = load_selected_frames(selection, study_root=OCCLUSION_STUDY_DIR)
        _ensure_safe_output_dir(output_dir, study_root=OCCLUSION_STUDY_DIR)

        detector = Detector(
            weights=config.model_path,
            device=config.device,
            imgsz=config.imgsz,
            conf=config.conf,
            iou=config.iou,
            classes=config.classes,
        )
        model = detector.load()
        model_info = _model_info_from_detector(detector, model, config_path=config_path, config=config)
        manifest = generate_preannotations(
            selected_frames,
            output_dir,
            detector.detect_cats,
            model_info=model_info,
            study_root=OCCLUSION_STUDY_DIR,
        )
    except (PreannotationError, OSError, ValueError, RuntimeError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2

    summary = {
        "output_dir": str(output_dir),
        "images_dir": str(output_dir / "images"),
        "manifest": str(output_dir / "preannotation_manifest.json"),
        "selected_count": len(manifest["images"]),
        "total_detections": sum(item["detection_count"] for item in manifest["images"]),
        "per_image": [
            {
                "video_key": item["video_key"],
                "frame_index": item["frame_index"],
                "detection_count": item["detection_count"],
                "scores": [det["score"] for det in item["detections"]],
            }
            for item in manifest["images"]
        ],
        "warnings": manifest["warnings"],
        "not_ground_truth": True,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
