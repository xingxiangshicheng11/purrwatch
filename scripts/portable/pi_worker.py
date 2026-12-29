"""Portable Raspberry Pi AI worker using the existing project Python API.

Calls PiDetector / VideoSource (sync RTSP, no P1.3 async changes) / optional
FramebufferDisplay / pipeline.run. No Torch, ORT or identity model is loaded.
Writes an atomic 0600 progress file (pid/frames/monotonic) for the launcher's
AI stall watchdog, matching the legacy launcher mechanism.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def _write_private_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(value, out, ensure_ascii=False, indent=2)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def _ensure_app_origin(app_file: str | Path, ai_service_dir: Path) -> None:
    """Guarantee imports resolve to the new deployment package ai-service, not old P1 scope app."""
    resolved = Path(app_file).resolve()
    expected_dir = (Path(ai_service_dir) / "app").resolve()
    if expected_dir != resolved.parent and expected_dir not in resolved.parents:
        raise RuntimeError(f"AI app 来源不是新部署包内 ai-service/app: 实际 {resolved}，期望位于 {expected_dir}")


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
    parser.add_argument("--progress-file", default="")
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
    ai_service_dir = (Path(__file__).resolve().parents[2] / "ai-service").resolve()
    runtime_src = args.runtime_src.resolve()
    if str(runtime_src) not in sys.path:
        sys.path.insert(0, str(runtime_src))
    if str(ai_service_dir) not in sys.path:
        sys.path.insert(0, str(ai_service_dir))
    try:
        import app

        _ensure_app_origin(app.__file__, ai_service_dir)
        from app.config import load_config
        from app.pi_main import PiDetector
        from app.pipeline import run
        from app.sources import VideoSource
    except Exception as exc:  # noqa: BLE001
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
    progress_path = Path(args.progress_file) if args.progress_file else None
    frames = 0
    last_report = 0.0

    def display_and_report(frame, observations, zones):
        nonlocal frames, last_report
        if display is not None:
            display(frame, observations, zones)
        frames += 1
        now = time.monotonic()
        if progress_path is not None and now - last_report >= 2:
            try:
                _write_private_json(progress_path, {"pid": os.getpid(), "frames": frames, "monotonic": now})
            except OSError as exc:
                logger.warning("写 AI 进度文件失败: %s", exc)
            last_report = now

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
            display=display_and_report,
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
