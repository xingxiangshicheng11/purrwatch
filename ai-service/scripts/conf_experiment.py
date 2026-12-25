"""YOLO26n + ByteTrack 置信度阈值对照实验（6 视频 × 3 阈值 = 18 组）。

- 从当前 configs/tracking.yaml 读取基准配置（conf=0.25），不修改也不覆盖该文件
- 除 conf 外全部沿用基准配置与现有视频读取/跟踪/可视化逻辑
- 每个视频独立子目录，每个阈值独立 conf_025 / conf_035 / conf_050 子目录
- 每组保存跟踪可视化视频与原始统计 JSON（含逐帧框/置信度/track_id）
- 汇总保存 summary.json；不覆盖历史输出目录（目录已存在时拒绝运行）
- 平均 FPS 口径与 tracking_main 的 --no-show 运行一致：模型加载后开始计时，
  包含检测跟踪、绘制与视频写出；检测和跟踪处理耗时单独统计 tracker.track 的耗时
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

AI_SERVICE_ROOT = Path(__file__).resolve().parents[1]
if str(AI_SERVICE_ROOT) not in sys.path:
    sys.path.insert(0, str(AI_SERVICE_ROOT))

from app.tracker import ByteTrackTracker  # noqa: E402
from app.tracking_main import AI_SERVICE_DIR, DEFAULT_CONFIG_PATH, TrackingConfig, load_tracking_config  # noqa: E402
from app.video_reader import VideoReader  # noqa: E402
from app.visualizer import TrackingVisualizer  # noqa: E402

EXPERIMENT_LABELS = ("A", "B", "C")
VIDEO_FILENAMES = (
    "Black and white cat.mp4",
    "Different situations.mp4",
    "Multiple cats are eating.mp4",
    "Multiple cats are partially blocked.mp4",
    "Multiple cats.mp4",
    "walking in the wild.mp4",
)
# 通过均匀抽取 16 个关键帧视觉核对得到的各视频参考猫数量（用于“检测框数量异常偏多”判定：
# 沿用已有实验的框数口径，检测框数 > 参考猫数量 记为异常偏多/重复框帧）。
# 猫数量恒定的视频直接使用核对到的每帧猫数；块遮挡视频猫数在 2~4 只间变化且无逐帧真值，
# 使用核对到的最大猫数 4 作为参考上界（只统计框数 >4 的必然异常偏多帧，避免误伤真实 4 猫帧）。
REFERENCE_CATS_BY_VIDEO = {
    "Black and white cat.mp4": 1,
    "Different situations.mp4": 1,  # 中间为同一只黑猫；首尾黑场内容为 0 只，仍以 >1 判定异常偏多
    "Multiple cats are eating.mp4": 3,
    "Multiple cats are partially blocked.mp4": 4,
    "Multiple cats.mp4": 2,
    "walking in the wild.mp4": 1,
}
EXPECTED_CATS_NOTES = {
    "Black and white cat.mp4": "关键帧核对：全程 1 只猫；异常偏多 = 框数 >1",
    "Different situations.mp4": "关键帧核对：中间为同一只黑猫（1 只），首尾为黑场；异常偏多 = 框数 >1",
    "Multiple cats are eating.mp4": "关键帧核对：3 只猫（两只橘白猫进食 + 一只灰狸花猫在后方）；异常偏多 = 框数 >3",
    "Multiple cats are partially blocked.mp4": (
        "关键帧核对：猫数量在 2~4 只间变化（遮挡/出入画面），无逐帧真值；"
        "以核对到的最大猫数 4 为参考上界，异常偏多 = 框数 >4（仅统计必然异常偏多帧，属保守下界）"
    ),
    "Multiple cats.mp4": "关键帧核对：2 只相互拥抱的猫；异常偏多 = 框数 >2",
    "walking in the wild.mp4": "关键帧核对：全程 1 只橘猫；异常偏多 = 框数 >1",
}
ID_SWITCH_NOTE = "未统计：没有逐帧真实身份标注，Track ID 变化不等同于真实 ID 切换，不能可靠统计"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _video_key(video_path: Path) -> str:
    return video_path.stem.replace(" ", "_")


def run_one(
    cfg: TrackingConfig,
    *,
    conf: float,
    video_path: Path,
    output_path: Path,
    expected_cats: int | None,
) -> dict[str, Any]:
    tracker = ByteTrackTracker(
        weights=cfg.model_path,
        device=cfg.device,
        imgsz=cfg.imgsz,
        conf=conf,
        iou=cfg.iou,
        classes=cfg.classes,
        tracker=cfg.tracker,
    )
    tracker.load()
    reader = VideoReader(video_path)
    visualizer: TrackingVisualizer | None = None
    frames_log: list[dict[str, Any]] = []
    started = time.perf_counter()
    try:
        visualizer = TrackingVisualizer(
            fps=reader.fps,
            frame_size=(reader.width, reader.height),
            output_path=output_path,
            show=False,
            save=True,
            line_width=cfg.line_width,
            show_fps=cfg.show_fps,
            show_frame_index=cfg.show_frame_index,
        )
        for frame_index, frame in enumerate(reader.frames(), 1):
            track_started = time.perf_counter()
            objects = tracker.track(frame)
            track_ms = (time.perf_counter() - track_started) * 1000.0
            elapsed = max(1e-6, time.perf_counter() - started)
            annotated = visualizer.draw(
                frame,
                objects,
                frame_index=frame_index,
                fps=frame_index / elapsed,
            )
            visualizer.write(annotated)
            frames_log.append(
                {
                    "frame_index": frame_index,
                    "track_ms": round(track_ms, 3),
                    "objects": [
                        {
                            "bbox": [round(v, 2) for v in obj.bbox],
                            "confidence": round(obj.confidence, 5),
                            "class_id": obj.class_id,
                            "class_name": obj.class_name,
                            "track_id": obj.track_id,
                        }
                        for obj in objects
                    ],
                }
            )
        elapsed = max(1e-6, time.perf_counter() - started)
        frames_processed = len(frames_log)
        frames_written = visualizer.frames_written
        width, height, fps, frame_count = reader.width, reader.height, reader.fps, reader.frame_count
    finally:
        if visualizer is not None:
            visualizer.close()
        reader.close()

    track_counts: dict[int, int] = {}
    for entry in frames_log:
        for obj in entry["objects"]:
            track_id = obj["track_id"]
            if track_id is not None:
                track_counts[track_id] = track_counts.get(track_id, 0) + 1

    counts = [len(entry["objects"]) for entry in frames_log]
    count_histogram: dict[str, int] = {}
    for count in counts:
        key = str(count)
        count_histogram[key] = count_histogram.get(key, 0) + 1
    track_ms_values = [float(entry["track_ms"]) for entry in frames_log]
    tracking_time_s = sum(track_ms_values) / 1000.0

    return {
        "status": "ok",
        "conf": conf,
        "video_filename": video_path.name,
        "video_path": str(video_path),
        "output_video": str(output_path),
        "width": width,
        "height": height,
        "source_fps": round(float(fps), 3),
        "total_frames": int(frame_count),
        "metadata_frame_count": int(frame_count),
        "frames_processed": frames_processed,
        "frames_written": frames_written,
        "total_detections": sum(counts),
        "average_detections_per_frame": round(sum(counts) / frames_processed, 4) if frames_processed else 0.0,
        "empty_detection_frames": sum(1 for count in counts if count == 0),
        "reference_cats": expected_cats,
        "expected_cats_per_frame": expected_cats,
        "abnormally_many_boxes_frames": (
            sum(1 for count in counts if count > expected_cats) if expected_cats is not None else None
        ),
        "max_simultaneous_targets": max(counts) if counts else 0,
        "detection_count_histogram": dict(sorted(count_histogram.items(), key=lambda item: int(item[0]))),
        "unique_track_ids": sorted(track_counts),
        "unique_track_id_count": len(track_counts),
        "track_id_frame_counts": {str(k): v for k, v in sorted(track_counts.items())},
        "tracking_time_s": round(tracking_time_s, 4),
        "tracking_time_ms_per_frame": round(sum(track_ms_values) / frames_processed, 3) if frames_processed else 0.0,
        "tracking_time_max_ms": round(max(track_ms_values), 3) if track_ms_values else 0.0,
        "processing_elapsed_s": round(elapsed, 3),
        "average_fps": round(frames_processed / elapsed, 3) if frames_processed else 0.0,
        "id_switch_count": None,
        "id_switch_note": ID_SWITCH_NOTE,
        "frames": frames_log,
    }


def _aggregate_by_conf(summary_runs: list[dict[str, Any]], confs: list[float]) -> dict[str, Any]:
    """按阈值汇总 6 个视频的总体指标（用于完整汇总 JSON）。"""
    result: dict[str, Any] = {}
    for conf in confs:
        runs = [run for run in summary_runs if run.get("status") == "ok" and run.get("conf") == conf]
        if not runs:
            result[f"{conf:.2f}"] = {"runs_completed": 0}
            continue
        frames_processed = sum(run["frames_processed"] for run in runs)
        total_detections = sum(run["total_detections"] for run in runs)
        total_elapsed = sum(run["processing_elapsed_s"] for run in runs)
        total_tracking_s = sum(run["tracking_time_s"] for run in runs)
        result[f"{conf:.2f}"] = {
            "runs_completed": len(runs),
            "total_frames": sum(run["total_frames"] for run in runs),
            "frames_processed": frames_processed,
            "total_detections": total_detections,
            "average_detections_per_frame": round(total_detections / frames_processed, 4) if frames_processed else 0.0,
            "empty_detection_frames": sum(run["empty_detection_frames"] for run in runs),
            "abnormally_many_boxes_frames": sum(
                run["abnormally_many_boxes_frames"] for run in runs if run["abnormally_many_boxes_frames"] is not None
            ),
            "max_simultaneous_targets": max(run["max_simultaneous_targets"] for run in runs),
            "sum_unique_track_ids_across_videos": sum(run["unique_track_id_count"] for run in runs),
            "tracking_time_s": round(total_tracking_s, 4),
            "tracking_time_ms_per_frame": round(total_tracking_s * 1000.0 / frames_processed, 3)
            if frames_processed
            else 0.0,
            "processing_elapsed_s": round(total_elapsed, 3),
            "average_fps_weighted": round(frames_processed / total_elapsed, 3) if total_elapsed > 0 else 0.0,
            "average_fps_mean_of_runs": round(sum(run["average_fps"] for run in runs) / len(runs), 3),
        }
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="conf 阈值对照实验（6 视频 × 3 阈值；保留 baseline tracking.yaml 不动）"
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH), help="基准配置（默认 configs/tracking.yaml）")
    parser.add_argument("--conf", type=float, nargs="+", default=[0.25, 0.35, 0.50], help="实验 conf 列表")
    parser.add_argument(
        "--experiment-name", default="conf_matrix_6videos_20261224", help="outputs/experiments 下的新目录名"
    )
    parser.add_argument("--video-dir", default=None, help="视频目录（默认使用基准配置 source_video 所在目录）")
    parser.add_argument("--videos", nargs="+", default=list(VIDEO_FILENAMES), help="参与实验的视频文件名列表")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING)
    baseline_path = Path(args.config).resolve()
    baseline_sha_before = _sha256(baseline_path)
    baseline_cfg = load_tracking_config(baseline_path)
    if baseline_cfg.conf != 0.25:
        raise SystemExit(f"基准配置 conf 应为 0.25，实际为 {baseline_cfg.conf}；拒绝继续以免基准被改动")

    confs = [float(c) for c in args.conf]
    if len(confs) > len(EXPERIMENT_LABELS):
        raise SystemExit(f"最多支持 {len(EXPERIMENT_LABELS)} 组阈值")
    video_dir = Path(args.video_dir).resolve() if args.video_dir else baseline_cfg.source_video.parent
    videos = [video_dir / name for name in args.videos]
    missing = [str(video) for video in videos if not video.is_file()]
    if missing:
        raise SystemExit(f"视频不存在: {missing}")

    experiment_dir = AI_SERVICE_DIR / "outputs" / "experiments" / args.experiment_name
    if experiment_dir.exists():
        raise SystemExit(f"实验目录已存在，拒绝覆盖已有结果: {experiment_dir}")
    old_raw = AI_SERVICE_DIR / "outputs" / "experiments" / "conf_matrix_20261224" / "conf_experiment_raw.json"
    old_raw_sha_before = _sha256(old_raw) if old_raw.is_file() else None
    experiment_dir.mkdir(parents=True)

    summary: dict[str, Any] = {
        "experiment_name": args.experiment_name,
        "experiment_dir": str(experiment_dir),
        "baseline_config": str(baseline_path),
        "baseline_conf": baseline_cfg.conf,
        "baseline_config_sha256_before": baseline_sha_before,
        "model_path": str(baseline_cfg.model_path),
        "device": baseline_cfg.device,
        "classes": list(baseline_cfg.classes),
        "iou": baseline_cfg.iou,
        "imgsz": baseline_cfg.imgsz,
        "tracker": baseline_cfg.tracker,
        "line_width": baseline_cfg.line_width,
        "show_fps": baseline_cfg.show_fps,
        "show_frame_index": baseline_cfg.show_frame_index,
        "confs": confs,
        "labels": list(EXPERIMENT_LABELS[: len(confs)]),
        "video_dir": str(video_dir),
        "videos": [video.name for video in videos],
        "reference_cats_by_video": {video.name: REFERENCE_CATS_BY_VIDEO.get(video.name) for video in videos},
        "expected_cats_by_video": {video.name: REFERENCE_CATS_BY_VIDEO.get(video.name) for video in videos},
        "expected_cats_notes": {video.name: EXPECTED_CATS_NOTES.get(video.name) for video in videos},
        "definitions": {
            "total_frames": "metadata_frame_count（视频元数据帧数）",
            "frames_processed": "实际完成检测/跟踪/绘制并写出的帧数",
            "average_detections_per_frame": "total_detections / frames_processed",
            "empty_detection_frames": "该帧检测框数量为 0 的帧数",
            "abnormally_many_boxes_frames": (
                "检测框数量 > 参考猫数量的帧数（沿用已有实验的框数口径；恒定猫数视频用关键帧核对的实际猫数，"
                "块遮挡视频猫数 2~4 只变化，使用核对最大猫数 4 作为参考上界）"
            ),
            "max_simultaneous_targets": "单帧最多检测框数量",
            "unique_track_id_count": "单次视频运行内不同 Track ID 个数",
            "tracking_time_s": "sum(tracker.track 每帧耗时)，仅检测+ByteTrack 跟踪，不含绘制/写视频",
            "average_fps": "frames_processed / processing_elapsed_s（模型加载后计时，含绘制与写视频）",
            "id_switch_count": ID_SWITCH_NOTE,
        },
        "previous_experiment_raw": str(old_raw),
        "previous_experiment_raw_sha256_before": old_raw_sha_before,
        "runs": [],
        "failures": [],
        "completion": {"expected_runs": len(videos) * len(confs), "completed_runs": 0, "failed_runs": 0},
    }

    def write_summary() -> None:
        summary_path = experiment_dir / "summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    for video_path in videos:
        video_key = _video_key(video_path)
        video_exp_dir = experiment_dir / video_key
        video_exp_dir.mkdir(parents=True, exist_ok=False)
        expected_cats = REFERENCE_CATS_BY_VIDEO.get(video_path.name)
        for label, conf in zip(EXPERIMENT_LABELS, confs):
            conf_tag = f"conf_{int(round(conf * 100)):03d}"
            conf_dir = video_exp_dir / conf_tag
            conf_dir.mkdir(parents=True, exist_ok=False)
            output_path = conf_dir / f"{video_key}_tracked.mp4"
            stats_path = conf_dir / "stats.json"
            run: dict[str, Any]
            try:
                run = run_one(
                    baseline_cfg,
                    conf=conf,
                    video_path=video_path,
                    output_path=output_path,
                    expected_cats=expected_cats,
                )
                run.update(
                    {
                        "label": label,
                        "video_key": video_key,
                        "stats_json": str(stats_path),
                        "expected_cats_note": EXPECTED_CATS_NOTES.get(video_path.name),
                    }
                )
                stats_path.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
                summary["runs"].append({k: v for k, v in run.items() if k != "frames"})
                summary["completion"]["completed_runs"] += 1
                summary["completion"]["failed_runs"] = len(summary["failures"])
                print(
                    f"[{label} conf={conf:.2f}] {video_key}: frames={run['frames_processed']}/{run['total_frames']}, "
                    f"det={run['total_detections']}, avg={run['average_detections_per_frame']:.3f}, "
                    f"empty={run['empty_detection_frames']}, abnormal_many={run['abnormally_many_boxes_frames']}, "
                    f"max_targets={run['max_simultaneous_targets']}, ids={run['unique_track_id_count']}, "
                    f"fps={run['average_fps']:.2f}, track_ms/f={run['tracking_time_ms_per_frame']:.2f}",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001 - 单组失败必须记录并继续其余组
                run = {
                    "status": "failed",
                    "label": label,
                    "conf": conf,
                    "video_key": video_key,
                    "video_filename": video_path.name,
                    "video_path": str(video_path),
                    "output_video": str(output_path),
                    "stats_json": str(stats_path),
                    "error_type": type(exc).__name__,
                    "error": str(exc),
                }
                stats_path.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
                summary["runs"].append(run)
                summary["failures"].append(run)
                summary["completion"]["failed_runs"] = len(summary["failures"])
                print(
                    f"[FAILED {label} conf={conf:.2f}] {video_path.name}: {type(exc).__name__}: {exc}",
                    flush=True,
                )
            write_summary()

    baseline_sha_after = _sha256(baseline_path)
    summary["baseline_config_sha256_after"] = baseline_sha_after
    summary["baseline_config_unchanged"] = baseline_sha_before == baseline_sha_after
    summary["previous_experiment_raw_sha256_after"] = _sha256(old_raw) if old_raw.is_file() else None
    summary["previous_experiment_raw_unchanged"] = old_raw_sha_before == summary["previous_experiment_raw_sha256_after"]
    summary["overall_by_conf"] = _aggregate_by_conf(summary["runs"], confs)
    write_summary()
    if not summary["baseline_config_unchanged"]:
        raise SystemExit("基准配置文件哈希在实验期间发生变化！")
    print(f"SUMMARY_JSON={experiment_dir / 'summary.json'}")
    print(
        f"COMPLETED={summary['completion']['completed_runs']}/{summary['completion']['expected_runs']} "
        f"FAILED={summary['completion']['failed_runs']} BASELINE_UNCHANGED={summary['baseline_config_unchanged']}"
    )
    return 1 if summary["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
