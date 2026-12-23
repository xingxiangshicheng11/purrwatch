"""AI 视觉服务命令行入口。

在 ai-service/ 目录下运行：
  python -m app.main --config configs/cam_bowls.yaml --dry-run --jsonl outputs/cam_bowls.jsonl
  python -m app.main --config configs/cam_bowls.yaml --source assets/videos/C001.mp4 --dry-run
  python -m app.main --config configs/cam_living.yaml            # MQTT 模式
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import ConfigError, load_config
from .pipeline import run
from .sources import SourceError

logger = logging.getLogger("app.main")

LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.main",
        description="PurrWatch AI 视觉服务：猫检测跟踪、区域事件、进食饮水候选、异常规则",
    )
    parser.add_argument("--config", required=True, help="摄像头配置文件路径，如 configs/cam_bowls.yaml")
    parser.add_argument("--source", default=None, help="覆盖配置中的 source（视频文件或 rtsp:// 地址）")
    parser.add_argument("--dry-run", action="store_true", help="不连接 MQTT，仅输出 JSONL/标准输出")
    parser.add_argument("--jsonl", default=None, help="JSONL 输出路径（与配置中 output.jsonl_path 等价，CLI 优先）")
    parser.add_argument("--annotated-video", default=None, help="标注视频输出路径（覆盖 output.annotated_video）")
    parser.add_argument(
        "--realtime",
        choices=["true", "false"],
        default=None,
        help="文件源是否按原速播放（true 模拟实时；false 离线加速评测）",
    )
    parser.add_argument("--max-frames", type=int, default=None, help="最多处理 N 帧后结束（调试用）")
    parser.add_argument("--log-level", default=None, choices=sorted(LOG_LEVELS), help="日志级别，覆盖配置")
    parser.add_argument("--check-config", action="store_true", help="只校验配置并打印摘要，不运行")
    return parser


def _print_config_summary(cfg) -> None:
    summary = {
        "camera_id": cfg.camera_id,
        "source": cfg.source,
        "source_type": cfg.source_type,
        "realtime": cfg.realtime,
        "model": {
            "weights": cfg.model.weights,
            "device": cfg.model.device,
            "imgsz": cfg.model.imgsz,
            "conf": cfg.model.conf,
        },
        "infer_fps": cfg.inference.infer_fps,
        "zones": {k: len(v) for k, v in cfg.zones.items()},
        "feeding_enabled": cfg.feeding.enabled,
        "identity_enabled": cfg.identity.enabled,
        "anomalies": {
            name: getattr(cfg.anomalies, name).enabled
            for name in ("zone_intrusion", "prolonged_stay", "cat_conflict", "abnormal_activity")
        },
        "mqtt": {
            "enabled": cfg.mqtt.enabled,
            "host": cfg.mqtt.host,
            "port": cfg.mqtt.port,
            "client_id": cfg.mqtt.client_id,
        },
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config)
    except ConfigError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2

    level_name = (args.log_level or cfg.output.log_level or "INFO").upper()
    if level_name not in LOG_LEVELS:
        level_name = "INFO"
    logging.basicConfig(
        level=getattr(logging, level_name),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )

    if args.realtime is not None:
        cfg.realtime = args.realtime == "true"
    if args.source:
        cfg.source = args.source
        if "://" in args.source:
            cfg.source_type = "rtsp"
    if args.dry_run:
        cfg.mqtt.enabled = False

    if args.check_config:
        _print_config_summary(cfg)
        return 0

    logger.info(
        "启动 AI 视觉服务: camera=%s source=%s type=%s infer_fps=%.1f device=%s dry_run=%s",
        cfg.camera_id,
        cfg.source,
        cfg.source_type,
        cfg.inference.infer_fps,
        cfg.model.device,
        args.dry_run,
    )
    try:
        stats = run(
            cfg,
            dry_run=args.dry_run,
            jsonl_path=Path(args.jsonl) if args.jsonl else None,
            annotated_video=Path(args.annotated_video) if args.annotated_video else None,
            source_override=args.source,
            realtime=args.realtime == "true" if args.realtime is not None else None,
            max_frames=args.max_frames,
        )
    except SourceError as exc:
        logger.error("视频源错误: %s", exc)
        print(f"[视频源错误] {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        logger.warning("收到中断信号，已停止")
        return 130
    except FileNotFoundError as exc:
        logger.error("文件不存在: %s", exc)
        print(f"[文件不存在] {exc}", file=sys.stderr)
        return 2

    print(json.dumps(stats.as_dict(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
