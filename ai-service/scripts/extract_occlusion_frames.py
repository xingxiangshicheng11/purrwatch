"""Stage B1：多猫遮挡研究候选帧抽帧工具。

支持四种选帧方式（帧号从 1 开始，时间戳按视频 FPS 计算，首帧为 0ms）：
- 固定间隔：--interval N（可配合 --time-range 在时间窗口内按间隔取帧）
- 指定帧号：--frames 1,25,40
- 连续帧区间：--frame-range 10:20（含端点，可重复或逗号分隔多个）
- 时间区间：--time-range START_S:END_S（含端点秒；单独使用时取区间内全部帧，配合 --interval 使用间隔）

输出原始分辨率 PNG（文件名包含视频名与原始帧号）、完整元数据 JSON；
可选生成空白人工标注模板（不填写任何 bbox/object_id/人工复核结论）。
所有输出目标存在时直接拒绝，绝不覆盖已有文件。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Sequence

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

import cv2  # noqa: E402

from app.tracking_main import frame_timestamp_ms  # noqa: E402
from app.video_reader import VideoOpenError, VideoReader  # noqa: E402

WORKSPACE_ROOT = AI_SERVICE_ROOT.parents[1]
DEFAULT_VIDEO_DIR = WORKSPACE_ROOT / "_ai_work_backup" / "ai-service" / "assets" / "videos"
DEFAULT_STUDY_DIR = AI_SERVICE_ROOT / "outputs" / "occlusion_study"
DEFAULT_EXTRACTED_DIR = DEFAULT_STUDY_DIR / "extracted_frames"
DEFAULT_METADATA_DIR = DEFAULT_STUDY_DIR / "metadata"
SCHEMA_VERSION = "1.0"


def sanitize_video_name(name: str) -> str:
    """把视频文件名（不含扩展名）转成文件名安全的 ASCII 标识。"""
    slug = re.sub(r"[^0-9A-Za-z]+", "_", Path(name).stem).strip("_")
    if not slug:
        raise ValueError(f"无法从视频名生成合法标识: {name!r}")
    return slug


def parse_frames_spec(value: str) -> list[int]:
    """解析逗号分隔的正整数帧号列表（从 1 开始）。"""
    tokens = [token.strip() for token in value.split(",") if token.strip()]
    if not tokens:
        raise ValueError("--frames 不能为空，应为逗号分隔的正整数帧号，如 1,25,40")
    frames: list[int] = []
    for token in tokens:
        if not re.fullmatch(r"\d+", token):
            raise ValueError(f"--frames 含非法帧号 {token!r}，应为正整数")
        frame_index = int(token)
        if frame_index < 1:
            raise ValueError(f"--frames 帧号必须从 1 开始，实际为 {frame_index}")
        frames.append(frame_index)
    return sorted(set(frames))


def parse_frame_ranges(values: Sequence[str]) -> list[tuple[int, int]]:
    """解析连续帧区间 START:END（含端点，1 起始）；支持重复参数或单个值内逗号分隔。"""
    ranges: list[tuple[int, int]] = []
    for raw in values:
        for token in raw.split(","):
            token = token.strip()
            if not token:
                continue
            match = re.fullmatch(r"(\d+):(\d+)", token)
            if match is None:
                raise ValueError(f"--frame-range 格式应为 START:END（1 起始正整数），实际为 {token!r}")
            start, end = int(match.group(1)), int(match.group(2))
            if start < 1 or end < start:
                raise ValueError(f"--frame-range 不合法（要求 1 <= START <= END）: {token!r}")
            ranges.append((start, end))
    if not ranges:
        raise ValueError("--frame-range 不能为空")
    return ranges


def parse_time_range(value: str) -> tuple[float, float]:
    """解析时间区间 START_S:END_S（秒，>=0，含端点）。"""
    parts = value.split(":")
    if len(parts) != 2:
        raise ValueError(f"--time-range 格式应为 START_S:END_S，实际为 {value!r}")
    try:
        start_s, end_s = float(parts[0]), float(parts[1])
    except ValueError as exc:
        raise ValueError(f"--time-range 起止时间必须为数字: {value!r}") from exc
    if not math.isfinite(start_s) or not math.isfinite(end_s) or start_s < 0 or end_s < start_s:
        raise ValueError(f"--time-range 不合法（要求 0 <= START_S <= END_S）: {value!r}")
    return start_s, end_s


def select_frames(
    total_frames: int,
    fps: float,
    *,
    interval: int | None = None,
    frames: Sequence[int] | None = None,
    frame_ranges: Sequence[tuple[int, int]] | None = None,
    time_range_s: tuple[float, float] | None = None,
) -> list[int]:
    """按指定模式返回从 1 开始的帧号列表；参数非法或越界时抛 ValueError。"""
    if isinstance(total_frames, bool) or not isinstance(total_frames, int) or total_frames < 1:
        raise ValueError(f"总帧数必须为正整数: {total_frames!r}")
    if not isinstance(fps, (int, float)) or isinstance(fps, bool) or not math.isfinite(float(fps)) or float(fps) <= 0:
        raise ValueError(f"fps 必须为正的有限数字: {fps!r}")

    if frames is not None:
        if interval is not None or frame_ranges is not None or time_range_s is not None:
            raise ValueError("--frames 不能与 --interval / --frame-range / --time-range 同时使用")
        if not frames:
            raise ValueError("--frames 不能为空")
        invalid = [
            frame
            for frame in frames
            if isinstance(frame, bool) or not isinstance(frame, int) or frame < 1 or frame > total_frames
        ]
        if invalid:
            raise ValueError(f"指定帧号越界或非法（总帧数 {total_frames}）: {invalid}")
        return sorted(set(int(frame) for frame in frames))

    if frame_ranges is not None:
        if interval is not None or time_range_s is not None:
            raise ValueError("--frame-range 不能与 --interval / --time-range 同时使用")
        if not frame_ranges:
            raise ValueError("--frame-range 不能为空")
        selected_set: set[int] = set()
        for start, end in frame_ranges:
            if (
                isinstance(start, bool)
                or isinstance(end, bool)
                or not isinstance(start, int)
                or not isinstance(end, int)
                or start < 1
                or end < start
                or end > total_frames
            ):
                raise ValueError(f"连续帧区间越界或非法（总帧数 {total_frames}）: ({start}, {end})")
            selected_set.update(range(start, end + 1))
        return sorted(selected_set)

    if interval is None and time_range_s is None:
        raise ValueError("必须指定 --interval、--frames、--frame-range 或 --time-range 之一")
    if interval is not None:
        if isinstance(interval, bool) or not isinstance(interval, int) or interval < 1:
            raise ValueError(f"--interval 必须为正整数: {interval!r}")
    step = interval if interval is not None else 1

    if time_range_s is None:
        candidates = list(range(1, total_frames + 1))
    else:
        start_s, end_s = time_range_s
        if (
            not isinstance(start_s, (int, float))
            or isinstance(start_s, bool)
            or not isinstance(end_s, (int, float))
            or isinstance(end_s, bool)
            or not math.isfinite(float(start_s))
            or not math.isfinite(float(end_s))
            or float(start_s) < 0
            or float(end_s) < float(start_s)
        ):
            raise ValueError(f"时间区间非法: {time_range_s!r}")
        start_ms = int(round(float(start_s) * 1000.0))
        end_ms = int(round(float(end_s) * 1000.0))
        candidates = [
            frame_index
            for frame_index in range(1, total_frames + 1)
            if start_ms <= frame_timestamp_ms(frame_index, float(fps)) <= end_ms
        ]
        if not candidates:
            raise ValueError(f"时间区间 {start_s}s~{end_s}s 内没有帧（视频总帧数 {total_frames}）")

    return candidates[::step]


def _selection_metadata(
    *,
    interval: int | None,
    frames: Sequence[int] | None,
    frame_ranges: Sequence[tuple[int, int]] | None,
    time_range_s: tuple[float, float] | None,
    selected: list[int],
) -> dict[str, Any]:
    if frames is not None:
        mode = "frames"
        effective_interval = None
    elif frame_ranges is not None:
        mode = "frame_ranges"
        effective_interval = None
    elif time_range_s is not None:
        mode = "time_range"
        effective_interval = interval if interval is not None else 1
    else:
        mode = "interval"
        effective_interval = interval
    return {
        "mode": mode,
        "interval": effective_interval,
        "frames": sorted(set(int(frame) for frame in frames)) if frames is not None else None,
        "frame_ranges": [[int(start), int(end)] for start, end in frame_ranges] if frame_ranges is not None else None,
        "time_range_s": [float(time_range_s[0]), float(time_range_s[1])] if time_range_s is not None else None,
        "selected_frame_count": len(selected),
    }


def build_blank_annotation(metadata: dict[str, Any]) -> dict[str, Any]:
    """由元数据生成空白人工标注模板；不填写任何 bbox/object_id/审核结论。"""
    frames = []
    for item in metadata["frames"]:
        frames.append(
            {
                "video": metadata["video"],
                "frame_index": item["frame_index"],
                "timestamp_ms": item["timestamp_ms"],
                "image_filename": item["filename"],
                "visible_cat_count": None,
                "occlusion_level": "unknown",
                "objects": [],
                "annotator": "",
                "review_status": "pending",
                "notes": "",
            }
        )
    return {
        "schema_version": SCHEMA_VERSION,
        "video": metadata["video"],
        "video_key": metadata["video_key"],
        "frames": frames,
    }


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json_exclusive(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def resolve_video_path(value: str | Path) -> Path:
    path = Path(value)
    if path.is_file():
        return path.resolve()
    if path.parent == Path("."):
        candidate = DEFAULT_VIDEO_DIR / path.name
        if candidate.is_file():
            return candidate.resolve()
    return path.resolve()


def extract_frames(
    video_path: str | Path,
    *,
    output_dir: str | Path,
    metadata_path: str | Path,
    video_key: str | None = None,
    annotation_template_path: str | Path | None = None,
    interval: int | None = None,
    frames: Sequence[int] | None = None,
    frame_ranges: Sequence[tuple[int, int]] | None = None,
    time_range_s: tuple[float, float] | None = None,
) -> dict[str, Any]:
    """提取指定帧并写出 PNG/元数据（可选空白标注模板）；任何目标存在时拒绝覆盖。"""
    resolved_video = resolve_video_path(video_path)
    output_dir = Path(output_dir)
    metadata_path = Path(metadata_path)
    template_path = Path(annotation_template_path) if annotation_template_path is not None else None
    key = video_key if video_key is not None else sanitize_video_name(resolved_video.name)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
        raise ValueError(f"video_key 只能包含字母/数字/下划线/点/连字符，实际为 {key!r}")

    targets = [("输出目录", output_dir), ("元数据文件", metadata_path)]
    if template_path is not None:
        targets.append(("标注模板文件", template_path))
    for label, target in targets:
        if target.exists():
            raise FileExistsError(f"{label}已存在，拒绝覆盖: {target}")
    if len({output_dir.resolve(), metadata_path.resolve(), template_path.resolve() if template_path else None}) < len(
        targets
    ):
        raise ValueError("输出目录、元数据文件与标注模板文件不能是同一路径")

    file_stem = sanitize_video_name(resolved_video.name)
    reader = VideoReader(resolved_video)
    frame_records: list[dict[str, Any]] = []
    temp_dir: Path | None = None
    try:
        with reader:
            selected = select_frames(
                reader.frame_count,
                reader.fps,
                interval=interval,
                frames=frames,
                frame_ranges=frame_ranges,
                time_range_s=time_range_s,
            )
            if not selected:
                raise ValueError("选帧结果为空")
            selection = _selection_metadata(
                interval=interval,
                frames=frames,
                frame_ranges=frame_ranges,
                time_range_s=time_range_s,
                selected=selected,
            )
            output_dir.parent.mkdir(parents=True, exist_ok=True)
            temp_dir = Path(tempfile.mkdtemp(prefix=f".{output_dir.name}_tmp_", dir=str(output_dir.parent)))
            selected_set = set(selected)
            for frame_index, frame in enumerate(reader.frames(), 1):
                if frame_index not in selected_set:
                    continue
                filename = f"{file_stem}_frame_{frame_index:06d}.png"
                png_path = temp_dir / filename
                if not cv2.imwrite(str(png_path), frame, [cv2.IMWRITE_PNG_COMPRESSION, 3]):
                    raise RuntimeError(f"PNG 写出失败: {frame_index} -> {png_path}")
                frame_records.append(
                    {
                        "frame_index": frame_index,
                        "timestamp_ms": frame_timestamp_ms(frame_index, reader.fps),
                        "filename": filename,
                        "width": int(frame.shape[1]),
                        "height": int(frame.shape[0]),
                        "file_size_bytes": png_path.stat().st_size,
                        "sha256": _sha256_file(png_path),
                    }
                )
            if len(frame_records) != len(selected):
                raise RuntimeError(f"实际解码帧数不足：预期 {len(selected)} 帧，实际写出 {len(frame_records)} 帧")
            width, height, fps, total_frames = reader.width, reader.height, reader.fps, reader.frame_count

        metadata: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "video": resolved_video.name,
            "video_key": key,
            "video_path": str(resolved_video),
            "video_file_size_bytes": resolved_video.stat().st_size,
            "video_sha256": _sha256_file(resolved_video),
            "width": int(width),
            "height": int(height),
            "fps": float(fps),
            "total_frames": int(total_frames),
            "duration_ms": int(round(total_frames * 1000.0 / fps)),
            "timestamp_formula": "round((frame_index - 1) * 1000 / fps)",
            "selection": selection,
            "extraction": {
                "tool": "scripts/extract_occlusion_frames.py",
                "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "output_dir": str(output_dir.resolve()),
                "frame_count": len(frame_records),
            },
            "frames": frame_records,
        }

        assert temp_dir is not None
        os.rename(temp_dir, output_dir)
        temp_dir = None
        _write_json_exclusive(metadata_path, metadata)
        if template_path is not None:
            _write_json_exclusive(template_path, build_blank_annotation(metadata))
        return metadata
    finally:
        if temp_dir is not None:
            shutil.rmtree(temp_dir, ignore_errors=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Stage B1 候选帧抽帧：支持固定间隔、指定帧号、连续帧区间、时间区间；PNG 原始分辨率；拒绝覆盖。"
    )
    parser.add_argument("--video", required=True, help="视频路径；只给文件名时自动在备份视频目录查找")
    parser.add_argument("--video-key", default=None, help="输出目录/元数据使用的视频标识；默认由视频名生成")
    parser.add_argument(
        "--output-dir", default=None, help="PNG 输出目录（默认 outputs/occlusion_study/extracted_frames/<video_key>）"
    )
    parser.add_argument(
        "--metadata", default=None, help="元数据 JSON 路径（默认 outputs/occlusion_study/metadata/<video_key>.json）"
    )
    parser.add_argument("--annotation-template", default=None, help="可选：空白人工标注模板 JSON 路径")
    parser.add_argument(
        "--interval",
        "--step",
        dest="interval",
        type=int,
        default=None,
        help="固定间隔 N 帧（正整数；可与 --time-range 联用）",
    )
    parser.add_argument("--frames", default=None, help="指定帧号，逗号分隔，例如 1,25,40（1 起始）")
    parser.add_argument(
        "--frame-range",
        "--frame-ranges",
        dest="frame_ranges",
        action="append",
        default=None,
        help="连续帧区间 START:END（含端点，1 起始），可重复或逗号分隔多个，如 10:20,30:35",
    )
    parser.add_argument(
        "--time-range", default=None, help="时间区间 START_S:END_S（秒，含端点）；单独使用取区间内全部帧"
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        frames_spec = parse_frames_spec(args.frames) if args.frames is not None else None
        frame_ranges = parse_frame_ranges(args.frame_ranges) if args.frame_ranges is not None else None
        time_range = parse_time_range(args.time_range) if args.time_range is not None else None
        if frames_spec is not None and (
            args.interval is not None or frame_ranges is not None or time_range is not None
        ):
            raise ValueError("--frames 不能与 --interval / --frame-range / --time-range 同时使用")
        if frame_ranges is not None and (args.interval is not None or time_range is not None):
            raise ValueError("--frame-range 不能与 --interval / --time-range 同时使用")
        if frames_spec is None and frame_ranges is None and args.interval is None and time_range is None:
            raise ValueError("必须指定 --interval、--frames、--frame-range 或 --time-range 之一")

        resolved_video = resolve_video_path(args.video)
        video_key = args.video_key if args.video_key is not None else sanitize_video_name(resolved_video.name)
        output_dir = Path(args.output_dir) if args.output_dir is not None else DEFAULT_EXTRACTED_DIR / video_key
        metadata_path = Path(args.metadata) if args.metadata is not None else DEFAULT_METADATA_DIR / f"{video_key}.json"
        template_path = Path(args.annotation_template) if args.annotation_template is not None else None
        metadata = extract_frames(
            resolved_video,
            output_dir=output_dir,
            metadata_path=metadata_path,
            video_key=video_key,
            annotation_template_path=template_path,
            interval=args.interval,
            frames=frames_spec,
            frame_ranges=frame_ranges,
            time_range_s=time_range,
        )
    except (ValueError, FileExistsError, VideoOpenError, FileNotFoundError, OSError, RuntimeError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2
    print(
        json.dumps(
            {
                "video": metadata["video"],
                "output_dir": str(output_dir),
                "metadata": str(metadata_path),
                "annotation_template": str(template_path) if template_path is not None else None,
                "selection": metadata["selection"],
                "frame_count": metadata["extraction"]["frame_count"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
