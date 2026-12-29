"""Portable Raspberry Pi AI worker using the existing project Python API.

Calls PiDetector / VideoSource (sync RTSP, no P1.3 async changes) / optional
FramebufferDisplay / pipeline.run. No Torch, ORT or identity model is loaded.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


def _resolve_display(display_mode: str, device: str, logger):
    if display_mode == "off":
        return None
    path = Path(device)
    if display_mode == "auto":
        if not path.exists() or not os.access(path, os.W_OK):
            logger.warning("LCD framebuffer 不可用或不可写，使用无屏模式: %s", device)
            return None
    from app.pi_main import FramebufferDisplay

    try:
        return FramebufferDisplay(device)
    except OSError as exc:
        if display_mode == "on":
            raise
        logger.warning("打开 LCD framebuffer 失败，使用无屏模式: %s", exc)
        return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="PurrWatch portable Pi AI worker (Python API)")
    parser.add_argument("--config", required=True)
    parser.add_argument("--runtime-src", required=True, type=Path)
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--threads", type=int, default=4, choices=range(1, 5))
    parser.add_argument("--display", choices=["auto", "on", "off"], default="auto")
    parser.add_argument("--framebuffer", default="/dev/fb0")
    parser.add_argument("--max-frames", type=int)
    parser.add_argument("--jsonl")
    parser.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    import logging

    args = build_parser().parse_args(argv)
    logger = logging.getLogger("purrwatch.pi_worker")
    if not args.runtime_src.is_dir():
        print(f"[错误] runtime-src 不存在: {args.runtime_src}", file=sys.stderr)
        return 2
    if not args.model_dir.is_dir():
        print(f"[错误] model-dir 不存在: {args.model_dir}", file=sys.stderr)
        return 2
    ai_service_dir = Path(__file__).resolve().parents[2] / "ai-service"
    sys.path.insert(0, str(ai_service_dir))
    sys.path.insert(0, str(args.runtime_src.resolve()))
    try:
        from app.config import load_config
        from app.pi_main import PiDetector
        from app.pipeline import run
        from app.sources import VideoSource
    except ImportError as exc:
        print(
            f"[错误] 无法导入 AI/Pi 运行时 {exc}；请使用 ~/purrwatch_pi_runtime/.venv 并检查 --runtime-src",
            file=sys.stderr,
        )
        return 2
    cfg = load_config(args.config)
    source_value = cfg.source
    if not source_value.startswith(("rtsp://", "http://", "https://", "rtmp://")):
        source_value = str(cfg.resolve_path(cfg.source))
    detector = PiDetector(args.model_dir, cfg, args.threads)
    display = _resolve_display(args.display, args.framebuffer, logger)
    try:
        stats = run(
            cfg,
            frame_source=VideoSource(
                source_value,
                cfg.source_type,
                infer_fps=cfg.inference.infer_fps,
                realtime=cfg.realtime,
                rtsp_transport=cfg.rtsp_transport,
                reconnect=True,
            ),
            detector_backend=detector,
            display=display,
            dry_run=args.dry_run,
            jsonl_path=args.jsonl,
            max_frames=args.max_frames,
        )
        print(json.dumps(stats.as_dict(), ensure_ascii=False), flush=True)
    except KeyboardInterrupt:
        return 130
    finally:
        if display is not None:
            display.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
