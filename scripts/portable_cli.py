#!/usr/bin/env python3
"""PurrWatch portable deployment CLI (Windows & Raspberry Pi common logic)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.portable.compose import check_port_conflicts, resolve_compose_settings  # noqa: E402
from scripts.portable.diagnostics import (  # noqa: E402
    DiagnosticContext,
    format_diagnostics_text,
    run_platform_diagnostics,
    summarize_results,
)
from scripts.portable.models import load_manifest, verify_models  # noqa: E402
from scripts.portable.paths import find_project_root, print_config_precedence  # noqa: E402


def _build_context(args: argparse.Namespace) -> DiagnosticContext:
    root = Path(args.root).resolve() if args.root else find_project_root()
    env = os.environ
    token = env.get("PURRWATCH_TOKEN", "")
    username = env.get("PURRWATCH_USERNAME", "")
    password = env.get("PURRWATCH_PASSWORD", "")
    mqtt_username = env.get("PURRWATCH_MQTT_USERNAME", "")
    mqtt_password = env.get("PURRWATCH_MQTT_PASSWORD", "")
    return DiagnosticContext(
        root=root,
        platform=args.platform,
        host=args.host,
        mqtt_host=args.mqtt_host or args.host,
        mqtt_port=args.mqtt_port,
        mqtt_username=mqtt_username,
        mqtt_password=mqtt_password,
        backend_url=args.backend_url,
        frontend_url=args.frontend_url,
        rtsp_host=args.rtsp_host or args.host,
        rtsp_port=args.rtsp_port,
        hls_url=args.hls_url,
        backend_port=args.backend_port,
        frontend_port=args.frontend_port,
        hls_port=args.hls_port,
        api_base=args.api_base,
        camera_id=args.camera_id,
        token=token,
        username=username,
        password=password,
        config_path=args.config,
        local_json_path=args.local_json,
        framebuffer_device=args.framebuffer,
        service_name=args.service_name,
        timeout=args.timeout,
        require_ai=args.require_ai,
        require_recording=args.require_recording,
        recording_python=getattr(args, "recording_python", None) or env.get("PURRWATCH_RECORDING_PYTHON") or None,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PurrWatch P1.1 portable deployment CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("root", help="输出自动定位的项目根目录")
    sub.add_parser("precedence", help="输出配置优先级")

    p_models = sub.add_parser("models", help="模型清单与 SHA256 校验")
    p_models.add_argument("action", choices=["list", "verify"])
    p_models.add_argument("--root", type=Path, default=None)
    p_models.add_argument("--model", default=None)
    p_models.add_argument("--manifest", default=None)
    p_models.add_argument("--json", dest="json_path", default="")

    p_diag = sub.add_parser("diagnose", help="一键环境诊断")
    p_diag.add_argument("--platform", choices=["auto", "windows", "pi"], default="auto")
    p_diag.add_argument("--root", type=Path, default=None)
    p_diag.add_argument("--host", default="127.0.0.1")
    p_diag.add_argument("--mqtt-host", default="")
    p_diag.add_argument("--mqtt-port", type=int, default=1883)
    p_diag.add_argument("--backend-url", default="")
    p_diag.add_argument("--frontend-url", default="")
    p_diag.add_argument("--rtsp-host", default="")
    p_diag.add_argument("--rtsp-port", type=int, default=8554)
    p_diag.add_argument("--hls-url", default="")
    p_diag.add_argument("--backend-port", type=int, default=8001)
    p_diag.add_argument("--frontend-port", type=int, default=8080)
    p_diag.add_argument("--hls-port", type=int, default=8888)
    p_diag.add_argument("--api-base", default="")
    p_diag.add_argument("--camera-id", default="cam_bowls")
    p_diag.add_argument("--config", default=None)
    p_diag.add_argument("--local-json", default=None)
    p_diag.add_argument("--framebuffer", default="/dev/fb0")
    p_diag.add_argument("--service-name", default="purrwatch-portable.service")
    p_diag.add_argument("--timeout", type=float, default=3.0)
    p_diag.add_argument("--require-ai", action="store_true")
    p_diag.add_argument(
        "--require-recording",
        "--with-recording",
        dest="require_recording",
        action="store_true",
        help="启用录像模式：FFmpeg/ffprobe/httpx 缺失或录像目录不可写时判定失败（默认仅警告）",
    )
    p_diag.add_argument(
        "--recording-python",
        default=None,
        help="实际执行录像脚本的 Python（用于检查 httpx；默认当前解释器或 PURRWATCH_RECORDING_PYTHON）",
    )
    p_diag.add_argument("--json", dest="json_path", default="")

    p_compose = sub.add_parser("compose", help="解析 Docker Compose 参数 / 端口检查")
    p_compose.add_argument("--root", type=Path, default=None)
    p_compose.add_argument("--host", default=None)
    p_compose.add_argument("--project-name", default=None)
    p_compose.add_argument("--container-prefix", default=None)
    p_compose.add_argument("--mqtt-port", type=int, default=None)
    p_compose.add_argument("--backend-port", type=int, default=None)
    p_compose.add_argument("--frontend-port", type=int, default=None)
    p_compose.add_argument("--rtsp-port", type=int, default=None)
    p_compose.add_argument("--hls-port", type=int, default=None)
    p_compose.add_argument("--check-ports", action="store_true")
    p_compose.add_argument("--json", dest="json_path", default="")

    p_pkg = sub.add_parser("package", help="生成树莓派独立部署压缩包及 SHA256")
    p_pkg.add_argument("--root", type=Path, default=None)
    p_pkg.add_argument("--name", default="purrwatch_p1_1_deployment_20261229")
    p_pkg.add_argument("--out-dir", default=None)
    p_pkg.add_argument("--verify-only", default=None, help="只校验 .sha256 文件")

    p_ai = sub.add_parser("ai-config", help="生成桌面 PyTorch AI 运行时本地 YAML（不改模板）")
    p_ai.add_argument("--root", type=Path, default=None)
    p_ai.add_argument("--base-config", default=None)
    p_ai.add_argument("--out", default=None)
    p_ai.add_argument("--source", default=None)
    p_ai.add_argument("--device", default=None)
    p_ai.add_argument("--weights", default=None)

    p_pi = sub.add_parser("pi", help="树莓派便携 launcher 命令")
    p_pi.add_argument("pi_args", nargs=argparse.REMAINDER)

    args = parser.parse_args(argv)
    if args.command == "root":
        print(find_project_root())
        return 0
    if args.command == "precedence":
        print(json.dumps(print_config_precedence(), ensure_ascii=False))
        return 0
    if args.command == "models":
        root = Path(args.root).resolve() if args.root else find_project_root()
        try:
            manifest = load_manifest(root, args.manifest)
        except Exception as exc:  # noqa: BLE001
            print(f"[错误] {exc}", file=sys.stderr)
            return 2
        if args.action == "list":
            payload = {
                "schema": manifest.get("schema"),
                "models": [
                    {
                        "model_id": model_id,
                        "kind": entry.get("kind"),
                        "description": entry.get("description"),
                        "sha256": entry.get("sha256"),
                        "files": {name: spec.get("sha256") for name, spec in (entry.get("files") or {}).items()},
                    }
                    for model_id, entry in manifest.get("models", {}).items()
                ],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0
        ids = [args.model] if args.model else None
        results = verify_models(root, model_ids=ids, manifest=manifest)
        payload = {"results": [item.as_dict() for item in results]}
        if args.json_path:
            target = Path(args.json_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        all_ok = all(item.status == "pass" for item in results)
        for item in results:
            print(f"[{item.status}] {item.model_id}: {item.detail}")
        return 0 if all_ok else 1
    if args.command == "diagnose":
        ctx = _build_context(args)
        results = run_platform_diagnostics(ctx)
        summary = summarize_results(results)
        if args.json_path:
            target = Path(args.json_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(format_diagnostics_text(results))
        if summary["failures"] > 0:
            return 1
        return 0
    if args.command == "compose":
        root = Path(args.root).resolve() if args.root else find_project_root()
        cli = {
            "host": args.host,
            "project_name": args.project_name,
            "container_prefix": args.container_prefix,
            "mqtt_port": args.mqtt_port,
            "backend_port": args.backend_port,
            "frontend_port": args.frontend_port,
            "rtsp_port": args.rtsp_port,
            "hls_port": args.hls_port,
        }
        settings = resolve_compose_settings(cli=cli, root=root)
        payload = settings.as_dict()
        if args.check_ports:
            payload["port_conflicts"] = check_port_conflicts(settings)
        if args.json_path:
            target = Path(args.json_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.command == "package":
        from scripts.portable.package import build_pi_package, verify_checksum_file

        if args.verify_only:
            ok, message = verify_checksum_file(Path(args.verify_only))
            print(message)
            return 0 if ok else 1
        root = Path(args.root).resolve() if args.root else find_project_root()
        result = build_pi_package(root, name=args.name, out_dir=args.out_dir)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "ai-config":
        from scripts.portable.ai_config import prepare_desktop_ai_config

        root = Path(args.root).resolve() if args.root else find_project_root()
        cli = {
            "base_config": args.base_config,
            "out": args.out,
            "source": args.source,
            "device": args.device,
            "weights": args.weights,
        }
        try:
            runtime = prepare_desktop_ai_config(root, cli=cli)
        except Exception as exc:  # noqa: BLE001
            print(f"[错误] {exc}", file=sys.stderr)
            return 2
        print(json.dumps(runtime.as_dict(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "pi":
        from scripts.portable.pi_launcher import main as pi_main

        return int(pi_main(args.pi_args))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
