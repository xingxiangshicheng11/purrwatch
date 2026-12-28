"""摄像头定时心跳发送器。

后台 ``POST /api/cameras/{camera_id}/heartbeat`` 负责更新摄像头在线状态与
``last_seen_ts_ms``；如果摄像头超过 ``offline_threshold_s``（默认 30 秒）没有心跳，
后台会自动判离线并生成“摄像头离线”告警。本脚本用于演示/集成环境定期发送心跳。

用法::

    python scripts/camera_heartbeat.py --camera-id cam_bowls
    python scripts/camera_heartbeat.py --camera-id cam_bowls --interval 10 --run-seconds 60
    python scripts/camera_heartbeat.py --camera-id cam_bowls --once
    python scripts/camera_heartbeat.py --camera-id cam_bowls --username demo --password demo123456
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_API_BASE = "http://127.0.0.1:8000"
DEFAULT_CAMERA_ID = "cam_bowls"
DEFAULT_INTERVAL = 10.0


def _now_ms() -> int:
    return int(time.time() * 1000)


def build_heartbeat_payload(now_ms: int | None = None, online: bool = True) -> dict:
    return {
        "online": bool(online),
        "ts_ms": int(now_ms if now_ms is not None else _now_ms()),
    }


def _request_json(
    method: str,
    url: str,
    payload: dict,
    token: str | None = None,
    timeout: float = 5.0,
) -> tuple[int, dict]:
    headers = {"Content-Type": "application/json; charset=utf-8", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8", errors="replace")
        return int(response.status), (json.loads(raw) if raw else {})


def login_for_token(api_base: str, username: str, password: str, timeout: float = 5.0) -> str:
    _, body = _request_json(
        "POST",
        f"{api_base.rstrip('/')}/api/auth/login",
        {"username": username, "password": password},
        timeout=timeout,
    )
    token = body.get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("login response has no access_token")
    return token


def heartbeat_once(
    api_base: str,
    camera_id: str,
    token: str,
    timeout: float = 5.0,
    now_ms: int | None = None,
    online: bool = True,
) -> tuple[int, dict]:
    quoted_id = urllib.parse.quote(camera_id, safe="")
    url = f"{api_base.rstrip('/')}/api/cameras/{quoted_id}/heartbeat"
    return _request_json(
        "POST",
        url,
        build_heartbeat_payload(now_ms=now_ms, online=online),
        token=token,
        timeout=timeout,
    )


def run_heartbeat_loop(
    api_base: str,
    camera_id: str,
    token: str,
    *,
    interval: float = DEFAULT_INTERVAL,
    run_seconds: float = 0.0,
    count: int = 0,
    timeout: float = 5.0,
    online: bool = True,
) -> int:
    started = time.monotonic()
    sent = 0
    while True:
        try:
            status, body = heartbeat_once(
                api_base,
                camera_id,
                token,
                timeout=timeout,
                online=online,
            )
            sent += 1
            print(
                f"[camera-heartbeat] ok camera={camera_id} status={body.get('status', status)} sent={sent}",
                flush=True,
            )
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as exc:
            if isinstance(exc, urllib.error.HTTPError):
                detail = exc.read().decode("utf-8", errors="replace")[:200]
                print(f"[camera-heartbeat] error HTTP {exc.code}: {detail}", file=sys.stderr, flush=True)
            else:
                print(f"[camera-heartbeat] error {exc}", file=sys.stderr, flush=True)
            if count == 1:
                return 1
        if count and sent >= count:
            return 0
        if run_seconds > 0 and time.monotonic() - started >= run_seconds:
            return 0
        sleep_for = interval
        if run_seconds > 0:
            remaining = run_seconds - (time.monotonic() - started)
            if remaining <= 0:
                return 0
            sleep_for = min(sleep_for, remaining)
        time.sleep(sleep_for)


def _positive_float(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive number")
    return number


def _non_negative_float(value: str) -> float:
    number = float(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or a positive number")
    return number


def _non_negative_int(value: str) -> int:
    number = int(value)
    if number < 0:
        raise argparse.ArgumentTypeError("must be zero or a positive integer")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PurrWatch 摄像头定时心跳发送器")
    parser.add_argument("--api-base", default=os.environ.get("PURRWATCH_API_BASE", DEFAULT_API_BASE))
    parser.add_argument("--camera-id", default=os.environ.get("PURRWATCH_CAMERA_ID", DEFAULT_CAMERA_ID))
    parser.add_argument("--token", default=os.environ.get("PURRWATCH_TOKEN", ""))
    parser.add_argument("--username", default=os.environ.get("PURRWATCH_USERNAME", ""))
    parser.add_argument("--password", default=os.environ.get("PURRWATCH_PASSWORD", ""))
    parser.add_argument("--interval", type=_positive_float, default=DEFAULT_INTERVAL)
    parser.add_argument("--run-seconds", type=_non_negative_float, default=0.0)
    parser.add_argument("--count", type=_non_negative_int, default=0)
    parser.add_argument("--timeout", type=_positive_float, default=5.0)
    parser.add_argument("--once", action="store_true", help="只发送一次心跳")
    args = parser.parse_args(argv)

    token = str(args.token or "").strip()
    if not token and args.username and args.password:
        try:
            token = login_for_token(args.api_base, args.username, args.password, timeout=args.timeout)
        except Exception as exc:  # noqa: BLE001 - CLI 下给出可读错误
            print(f"[camera-heartbeat] login failed: {exc}", file=sys.stderr)
            return 1
    if not token:
        print(
            "[camera-heartbeat] 缺少 token：请设置 PURRWATCH_TOKEN 或传 --token，或提供 --username/--password 登录",
            file=sys.stderr,
        )
        return 1

    count = 1 if args.once else args.count
    try:
        return run_heartbeat_loop(
            args.api_base,
            args.camera_id,
            token,
            interval=args.interval,
            run_seconds=args.run_seconds,
            count=count,
            timeout=args.timeout,
        )
    except KeyboardInterrupt:
        print("[camera-heartbeat] stopped", flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
