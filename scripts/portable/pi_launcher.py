"""Portable Raspberry Pi service launcher (P1.1).

Coordinates camera capture -> FFmpeg RTSP publish -> portable AI worker ->
MQTT (AI publisher) -> camera heartbeat. Reuses the existing Pi venv/NCNN
model/Python runtime and existing local.json/YAML config; does not modify old
launcher directories, old systemd services, drivers or system config.

The FFmpeg progress health check keeps BOTH `frame` and `out_time_us`.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import shlex
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.portable.ffmpeg_progress import Progress  # noqa: E402
from scripts.portable.models import verify_model  # noqa: E402
from scripts.portable.paths import (  # noqa: E402
    coerce_bool,
    find_project_root,
    get_nested,
    load_dotenv,
    redact_mapping,
    redact_text,
)

logger = logging.getLogger("purrwatch.pi_launcher")

DEFAULT_CONFIG_REL = Path("deploy") / "portable" / "pi" / "pi_cam_bowls.yaml"
RUNTIME_REL = Path("storage") / "portable" / "pi"


@dataclass
class PiSettings:
    root: Path
    config_path: Path
    runtime_src: Path | None
    model_dir: Path | None
    local_json_path: Path | None
    runtime_dir: Path
    host: str
    api_port: int
    rtsp_port: int
    camera_id: str
    mqtt_host: str
    mqtt_port: int
    mqtt_username: str
    mqtt_password: str
    api_base: str
    token: str
    username: str
    password: str
    rtsp_url: str
    framebuffer_device: str
    display_mode: str
    threads: int
    infer_fps: float
    event_profile: str
    python_executable: str
    dry_run: bool
    jsonl_path: str | None
    heartbeat_interval: float
    progress_timeout_s: float
    camera_command: str
    ffmpeg_command: str
    sources: dict[str, str] = field(default_factory=dict)

    def public_dict(self) -> dict[str, Any]:
        data = {key: value for key, value in self.__dict__.items() if key not in {"sources"}}
        data["root"] = str(self.root)
        for key in ("config_path", "runtime_src", "model_dir", "local_json_path", "runtime_dir"):
            data[key] = None if data[key] is None else str(data[key])
        data["sources"] = dict(self.sources)
        return redact_mapping(data)


def _local_lookup(local_json: Mapping[str, Any] | None, aliases: list[tuple[str, ...]]) -> Any:
    if not isinstance(local_json, Mapping):
        return None
    for alias in aliases:
        value = get_nested(local_json, alias)
        if value is not None and value != "":
            return value
    return None


def _load_local_json(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def check_local_json_permissions(path: Path | None) -> str | None:
    """Legacy launcher requires local.json mode 0600; return a warning if too open on POSIX."""
    if path is None or os.name == "nt" or not path.is_file():
        return None
    try:
        mode = path.stat().st_mode & 0o777
    except OSError:
        return None
    if mode & 0o077:
        return f"local.json 权限过宽（{oct(mode)}），建议 chmod 600 local.json（旧 launcher 会拒绝）"
    return None


def _find_default_config(root: Path) -> Path:
    """Prefer the existing real Pi edge YAML read-only (no overwrite), fallback to portable template."""
    legacy = Path.home() / "purrwatch_p1_scope_edge" / "configs" / "p1_cam_bowls.yaml"
    if legacy.is_file():
        return legacy
    return root / DEFAULT_CONFIG_REL


def _default_python_executable(env: Mapping[str, str]) -> str:
    """Always use the existing venv Python path (never replace with system python / readlink target)."""
    override = str(env.get("PURRWATCH_PI_PYTHON") or "").strip()
    if override:
        return override
    venv_python = Path.home() / "purrwatch_pi_runtime" / ".venv" / "bin" / "python"
    if venv_python.exists():
        return str(venv_python)  # keep symlink path; do NOT resolve to /usr/bin/python3.13
    return sys.executable


def find_pi_runtime_src(root: Path, env: Mapping[str, str], override: str | None = None) -> Path | None:
    candidates: list[Path] = []
    if override:
        candidates.append(Path(override).expanduser())
    raw_env = str(env.get("PURRWATCH_PI_RUNTIME_SRC") or "").strip()
    if raw_env:
        candidates.append(Path(raw_env).expanduser())
    for base in (
        Path.home() / "purrwatch_pi_runtime",
        Path.home() / "purrwatch_pi_runtime" / "src",
        Path.home() / "purrwatch_pi_lightweight_pipeline_eval",
        Path.home() / "purrwatch_pi_lightweight_pipeline_eval" / "src",
        root / "deployment" / "raspberry_pi_runtime" / "src",
        root / "deployment" / "raspberry_pi_lightweight_pipeline" / "src",
    ):
        candidates.append(base)
        for ancestor in server_ancestors(root):
            candidates.append(
                ancestor
                / "deployment"
                / "raspberry_pi_lightweight_pipeline"
                / "deployment_package_b1_16_2c_6_1"
                / "src"
            )
    for candidate in candidates:
        if (candidate / "pi_runtime" / "tracker_standalone.py").is_file():
            return candidate.resolve()
    return None


def server_ancestors(root: Path) -> list[Path]:
    return list(root.resolve().parents[:3])


def resolve_pi_settings(
    root: Path,
    *,
    cli: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    local_json_path: str | Path | None = None,
) -> PiSettings:
    env = os.environ if env is None else env
    cli = cli or {}
    dotenv = load_dotenv(root=root)

    candidate_local: list[Path] = []
    if local_json_path:
        candidate_local.append(Path(local_json_path).expanduser())
    elif cli.get("local_json"):
        candidate_local.append(Path(str(cli["local_json"])).expanduser())
    if env.get("PURRWATCH_PI_LOCAL_JSON"):
        candidate_local.append(Path(env["PURRWATCH_PI_LOCAL_JSON"]).expanduser())
    candidate_local.extend(
        [
            Path.home() / "purrwatch-launcher" / "local.json",
            root / "deploy" / "portable" / "pi" / "local.json",
        ]
    )
    local_path = next((path for path in candidate_local if path.is_file()), None)
    local_json = _load_local_json(local_path)

    def pick(
        key: str,
        env_keys: tuple[str, ...] = (),
        aliases: list[tuple[str, ...]] | None = None,
        default: Any = None,
        base_value: Any = None,
    ) -> tuple[Any, str]:
        cli_value = cli.get(key)
        if cli_value is not None and cli_value != "":
            return cli_value, "cli"
        for env_key in env_keys:
            value = str(env.get(env_key, "")).strip()
            if value:
                return value, "process_env"
        local_value = _local_lookup(local_json, aliases or [])
        if local_value is not None:
            return local_value, "local_json"
        dotenv_value = dotenv.get(env_keys[0]) if env_keys else None
        if dotenv_value not in (None, ""):
            return dotenv_value, "dotenv"
        if base_value not in (None, ""):
            return base_value, "config_yaml"
        return default, "defaults"

    # Default YAML: reuse existing real Pi edge config read-only when present, else portable template.
    config_raw, config_source = pick(
        "config_path",
        ("PURRWATCH_PI_CONFIG",),
        [("config_path",), ("runtime", "config_path"), ("config",)],
        default=str(_find_default_config(root)),
    )
    config_path = Path(str(config_raw)).expanduser()
    if not config_path.is_absolute():
        config_path = (root / config_path).resolve()

    base_cfg: dict[str, Any] = {}
    if config_path.is_file():
        try:
            import yaml

            loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                base_cfg = loaded
        except Exception as exc:  # noqa: BLE001
            logger.warning("读取基础配置失败（稍后 worker 会报错）: %s", redact_text(exc))

    base_camera = str(base_cfg.get("camera_id") or "cam_bowls")
    camera_id, camera_source = pick(
        "camera_id",
        ("PURRWATCH_CAMERA_ID", "PURRWATCH_PI_CAMERA_ID"),
        [("camera_id",), ("camera", "id"), ("camera", "camera_id"), ("ai", "camera_id")],
        default=base_camera,
        base_value=base_camera,
    )
    camera_id = str(camera_id)

    # Legacy local.json field: top-level `host` is the shared Windows IPv4 (API/MQTT/RTSP).
    host_raw, host_source = pick(
        "host",
        ("PURRWATCH_PI_HOST", "PURRWATCH_HOST"),
        [("host",), ("windows_host",), ("server", "host")],
        default=None,
    )
    host_value = str(host_raw) if host_raw not in (None, "") else ""

    base_mqtt = base_cfg.get("mqtt") if isinstance(base_cfg.get("mqtt"), dict) else {}
    mqtt_host, mqtt_host_source = pick(
        "mqtt_host",
        ("PURRWATCH_MQTT_HOST",),
        [("mqtt_host",), ("mqtt", "host"), ("broker", "host"), ("broker_host",), ("broker", "ip"), ("host",)],
        default=str(base_mqtt.get("host") or host_value or "127.0.0.1"),
        base_value=base_mqtt.get("host"),
    )
    mqtt_port_raw, mqtt_port_source = pick(
        "mqtt_port",
        ("PURRWATCH_MQTT_PORT",),
        [("mqtt_port",), ("mqtt", "port"), ("broker", "port"), ("broker_port",)],
        default=str(base_mqtt.get("port") or 1883),
        base_value=base_mqtt.get("port"),
    )
    mqtt_username, _ = pick(
        "mqtt_username",
        ("PURRWATCH_MQTT_USERNAME",),
        [("mqtt_username",), ("mqtt", "username"), ("broker", "username")],
        default=str(base_mqtt.get("username") or ""),
        base_value=base_mqtt.get("username"),
    )
    mqtt_password, _ = pick(
        "mqtt_password",
        ("PURRWATCH_MQTT_PASSWORD",),
        [("mqtt_password",), ("mqtt", "password"), ("broker", "password")],
        default=str(base_mqtt.get("password") or ""),
        base_value=base_mqtt.get("password"),
    )
    api_port_raw, api_port_source = pick(
        "api_port",
        ("PURRWATCH_API_PORT", "PURRWATCH_BACKEND_PORT"),
        [("api_port",), ("backend_port",), ("api", "port")],
        default=8001,
    )
    api_base_raw, api_base_source = pick(
        "api_base",
        ("PURRWATCH_API_BASE", "PURRWATCH_BACKEND_URL"),
        [("api_base",), ("backend_url",), ("api", "base"), ("api", "url"), ("server", "url")],
        default=None,
    )
    token, _ = pick("token", ("PURRWATCH_TOKEN",), [("token",), ("api", "token")], default="")
    username, _ = pick(
        "username",
        ("PURRWATCH_USERNAME",),
        [("username",), ("api", "username"), ("auth", "username")],
        default="",
    )
    password, _ = pick(
        "password",
        ("PURRWATCH_PASSWORD",),
        [("password",), ("api", "password"), ("auth", "password")],
        default="",
    )
    rtsp_port_raw, rtsp_port_source = pick(
        "rtsp_port",
        ("PURRWATCH_PI_RTSP_PORT", "PURRWATCH_RTSP_PORT"),
        [("rtsp_port",), ("rtsp", "port")],
        default=8554,
    )
    rtsp_url_raw, rtsp_url_source = pick(
        "rtsp_url",
        ("PURRWATCH_PI_RTSP_URL", "PURRWATCH_RTSP_URL"),
        [("rtsp_url",), ("rtsp", "url"), ("rtsp", "publish_url"), ("stream", "rtsp_url"), ("media", "rtsp_url")],
        default=None,
    )
    framebuffer, _ = pick(
        "framebuffer",
        ("PURRWATCH_PI_FRAMEBUFFER",),
        [("framebuffer",), ("framebuffer_device",), ("display", "device"), ("lcd", "device")],
        default="/dev/fb0",
    )
    display_mode, _ = pick(
        "display_mode",
        ("PURRWATCH_PI_DISPLAY",),
        [("display_mode",), ("display", "mode")],
        default="auto",
    )
    threads_raw, _ = pick(
        "threads",
        ("PURRWATCH_PI_THREADS",),
        [("threads",), ("ai", "threads"), ("ncnn_threads",)],
        default=4,
    )
    infer_fps_raw, infer_fps_source = pick(
        "infer_fps",
        ("PURRWATCH_PI_INFER_FPS",),
        [("infer_fps",), ("inference", "infer_fps")],
        default=2.0,
    )
    event_profile_raw, event_profile_source = pick(
        "event_profile",
        ("PURRWATCH_PI_EVENT_PROFILE",),
        [("event_profile",), ("events", "profile")],
        default="behavior_a",
    )
    dry_run_raw, dry_source = pick(
        "dry_run",
        ("PURRWATCH_PI_DRY_RUN",),
        [("dry_run",), ("ai", "dry_run")],
        default=False,
    )
    jsonl_path, _ = pick(
        "jsonl_path",
        ("PURRWATCH_PI_JSONL",),
        [("jsonl_path",), ("ai", "jsonl_path")],
        default=None,
    )
    heartbeat_raw, _ = pick(
        "heartbeat_interval",
        ("PURRWATCH_PI_HEARTBEAT_INTERVAL",),
        [("heartbeat_interval",), ("heartbeat", "interval")],
        default=10,
    )
    progress_timeout_raw, _ = pick(
        "progress_timeout",
        ("PURRWATCH_PI_PROGRESS_TIMEOUT",),
        [("progress_timeout",), ("ffmpeg", "progress_timeout")],
        default=8.0,
    )
    runtime_src_raw, runtime_source = pick(
        "runtime_src",
        ("PURRWATCH_PI_RUNTIME_SRC",),
        [("runtime_src",), ("runtime", "src")],
        default=None,
    )
    model_dir_raw, model_source = pick(
        "model_dir",
        ("PURRWATCH_PI_MODEL_DIR", "PURRWATCH_NCNN_MODEL_DIR"),
        [("model_dir",), ("model", "dir"), ("models", "ncnn_dir")],
        default=None,
    )
    camera_command, _ = pick(
        "camera_command",
        ("PURRWATCH_PI_CAMERA_CMD",),
        [("camera_command",), ("capture", "command")],
        default="",
    )
    ffmpeg_command, _ = pick(
        "ffmpeg_command",
        ("PURRWATCH_PI_FFMPEG_CMD",),
        [("ffmpeg_command",), ("publish", "command")],
        default="",
    )
    runtime_dir_raw, _ = pick(
        "runtime_dir",
        ("PURRWATCH_PI_RUNTIME_DIR",),
        [("runtime_dir",)],
        default=str(root / RUNTIME_REL),
    )
    runtime_dir = Path(str(runtime_dir_raw)).expanduser()
    if not runtime_dir.is_absolute():
        runtime_dir = (root / runtime_dir).resolve()

    runtime_src = find_pi_runtime_src(root, env, str(runtime_src_raw) if runtime_src_raw else None)
    model_dir: Path | None = None
    if model_dir_raw:
        try:
            model_result = verify_model("pi_yolo26n_cat_ncnn_fp16_640", root=root, env=env, override=str(model_dir_raw))
            if model_result.status == "pass" and model_result.path:
                model_dir = Path(model_result.path)
            else:
                logger.warning("指定模型目录校验失败: %s", model_result.detail)
                model_source = f"{model_source}:failed"
        except Exception as exc:  # noqa: BLE001
            logger.warning("指定模型目录校验异常: %s", exc)
            model_dir = None
            model_source = f"{model_source}:failed"
    else:
        try:
            model_result = verify_model("pi_yolo26n_cat_ncnn_fp16_640", root=root, env=env)
            if model_result.status == "pass" and model_result.path:
                model_dir = Path(model_result.path)
        except Exception:  # noqa: BLE001
            model_dir = None

    try:
        mqtt_port = int(str(mqtt_port_raw))
    except ValueError:
        mqtt_port = 1883
    try:
        api_port = int(str(api_port_raw))
    except ValueError:
        api_port = 8001
    try:
        rtsp_port = int(str(rtsp_port_raw))
    except ValueError:
        rtsp_port = 8554
    try:
        threads = min(4, max(1, int(str(threads_raw))))
    except ValueError:
        threads = 4
    try:
        infer_fps = float(str(infer_fps_raw))
        if infer_fps <= 0:
            raise ValueError
    except ValueError:
        infer_fps = 2.0
    try:
        heartbeat_interval = max(1.0, float(str(heartbeat_raw)))
    except ValueError:
        heartbeat_interval = 10.0
    try:
        progress_timeout = float(str(progress_timeout_raw))
        if progress_timeout <= 0:
            raise ValueError
    except ValueError:
        progress_timeout = 8.0
    event_profile = str(event_profile_raw or "behavior_a")
    if event_profile not in {"legacy_test", "behavior_a", "config"}:
        event_profile = "behavior_a"

    api_host = host_value or str(mqtt_host)
    if api_base_raw not in (None, ""):
        api_base = str(api_base_raw)
    else:
        api_base = f"http://{api_host}:{api_port}"
        api_base_source = host_source if host_value else mqtt_host_source
    if rtsp_url_raw not in (None, ""):
        rtsp_url = str(rtsp_url_raw)
    else:
        rtsp_url = f"rtsp://{api_host}:{rtsp_port}/{camera_id}"
        rtsp_url_source = host_source if host_value else mqtt_host_source

    return PiSettings(
        root=root,
        config_path=config_path,
        runtime_src=runtime_src,
        model_dir=model_dir,
        local_json_path=local_path,
        runtime_dir=runtime_dir,
        host=api_host,
        api_port=api_port,
        rtsp_port=rtsp_port,
        camera_id=camera_id,
        mqtt_host=str(mqtt_host),
        mqtt_port=mqtt_port,
        mqtt_username=str(mqtt_username or ""),
        mqtt_password=str(mqtt_password or ""),
        api_base=str(api_base or ""),
        token=str(token or ""),
        username=str(username or ""),
        password=str(password or ""),
        rtsp_url=str(rtsp_url),
        framebuffer_device=str(framebuffer),
        display_mode=str(display_mode),
        threads=threads,
        infer_fps=infer_fps,
        event_profile=event_profile,
        python_executable=_default_python_executable(env),
        dry_run=coerce_bool(dry_run_raw),
        jsonl_path=str(jsonl_path) if jsonl_path else None,
        heartbeat_interval=heartbeat_interval,
        progress_timeout_s=progress_timeout,
        camera_command=str(camera_command or ""),
        ffmpeg_command=str(ffmpeg_command or ""),
        sources={
            "config_path": config_source,
            "camera_id": camera_source,
            "host": host_source if host_value else "defaults",
            "api_port": api_port_source,
            "api_base": api_base_source,
            "rtsp_port": rtsp_port_source,
            "rtsp_url": rtsp_url_source,
            "mqtt_host": mqtt_host_source,
            "mqtt_port": mqtt_port_source,
            "infer_fps": infer_fps_source,
            "event_profile": event_profile_source,
            "dry_run": dry_source,
            "runtime_src": runtime_source,
            "model_dir": model_source,
            "local_json": "local_json" if local_path else "missing",
        },
    )


def build_runtime_config(settings: PiSettings, *, out_path: Path | None = None) -> Path:
    """Write a resolved YAML config under storage/portable/pi (never overwrites templates/old edge config).

    Mirrors the verified legacy Pi worker overrides:
    - camera_id must match base config;
    - source = rtsp://host:rtsp_port/camera_id, TCP, infer_fps default 2.0, device cpu;
    - identity.enabled = false; mqtt enabled with host/port from local.json;
    - feeding disabled; event profile: behavior_a (default formal contract: feeding/zone_intrusion off,
      keep pure-vision anomalies from config), legacy_test (explicit debug: all AI anomalies off),
      config (keep base);
    - output jsonl/annotated/snapshot disabled (no unbounded files).
    """
    import yaml

    if not settings.config_path.is_file():
        raise FileNotFoundError(f"Pi AI 配置不存在: {settings.config_path}")
    data = yaml.safe_load(settings.config_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Pi AI 配置根节点不是映射: {settings.config_path}")
    base_camera = str(data.get("camera_id") or "")
    if base_camera and base_camera != settings.camera_id:
        raise RuntimeError(f"camera_id 与现有配置不一致: local={settings.camera_id}, config={base_camera}")
    data["camera_id"] = settings.camera_id
    data["source"] = settings.rtsp_url
    data["source_type"] = "rtsp"
    data["rtsp_transport"] = "tcp"
    model = data.setdefault("model", {})
    if not isinstance(model, dict):
        model = {}
        data["model"] = model
    model["device"] = "cpu"
    inference = data.setdefault("inference", {})
    if not isinstance(inference, dict):
        inference = {}
        data["inference"] = inference
    inference["infer_fps"] = settings.infer_fps
    inference.setdefault("tracker", "bytetrack.yaml")
    identity = data.setdefault("identity", {})
    if not isinstance(identity, dict):
        identity = {}
        data["identity"] = identity
    identity["enabled"] = False
    mqtt = data.setdefault("mqtt", {})
    if not isinstance(mqtt, dict):
        mqtt = {}
        data["mqtt"] = mqtt
    mqtt["enabled"] = True
    mqtt["host"] = settings.mqtt_host
    mqtt["port"] = settings.mqtt_port
    if settings.mqtt_username:
        mqtt["username"] = settings.mqtt_username
    if settings.mqtt_password:
        mqtt["password"] = settings.mqtt_password
    mqtt.setdefault("client_id", f"purrwatch-ai-{settings.camera_id}-portable")
    feeding = data.setdefault("feeding", {})
    if not isinstance(feeding, dict):
        feeding = {}
        data["feeding"] = feeding
    feeding["enabled"] = False
    anomalies = data.setdefault("anomalies", {})
    if not isinstance(anomalies, dict):
        anomalies = {}
        data["anomalies"] = anomalies
    zone_intrusion = anomalies.setdefault("zone_intrusion", {})
    if not isinstance(zone_intrusion, dict):
        zone_intrusion = {}
        anomalies["zone_intrusion"] = zone_intrusion
    if settings.event_profile in {"legacy_test", "behavior_a"}:
        zone_intrusion["enabled"] = False
    if settings.event_profile == "legacy_test":
        for kind in ("prolonged_stay", "cat_conflict", "abnormal_activity"):
            section = anomalies.setdefault(kind, {})
            if not isinstance(section, dict):
                section = {}
                anomalies[kind] = section
            section["enabled"] = False
    output = data.setdefault("output", {})
    if not isinstance(output, dict):
        output = {}
        data["output"] = output
    for key in ("jsonl_path", "annotated_video", "snapshot_dir"):
        output[key] = None
    target = out_path or (settings.runtime_dir / "pi_runtime_config.yaml")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    return target


def build_camera_command(settings: PiSettings, *, which=shutil.which) -> list[str]:
    """Exact verified legacy rpicam-vid args; libcamera fallback; override via CAMERA_CMD/local.json."""
    if settings.camera_command.strip():
        return shlex.split(settings.camera_command, posix=os.name != "nt")
    exe = which("rpicam-vid") or which("libcamera-vid")
    if not exe:
        raise RuntimeError(
            "缺少命令: rpicam-vid（或 libcamera-vid）；请复用实机已验证命令并通过 PURRWATCH_PI_CAMERA_CMD 指定"
        )
    if Path(exe).name.startswith("rpicam"):
        return [
            exe,
            "-t",
            "0",
            "--width",
            "640",
            "--height",
            "480",
            "--framerate",
            "30",
            "--codec",
            "h264",
            "--inline",
            "--nopreview",
            "-o",
            "-",
        ]
    return [
        exe,
        "--timeout",
        "0",
        "--width",
        "640",
        "--height",
        "480",
        "--framerate",
        "30",
        "--codec",
        "h264",
        "--inline",
        "--nopreview",
        "-o",
        "-",
    ]


def build_ffmpeg_publish_command(settings: PiSettings, *, ffmpeg_exe: str | None = None) -> list[str]:
    if settings.ffmpeg_command.strip():
        raw = shlex.split(settings.ffmpeg_command, posix=os.name != "nt")
        return [part.replace("{rtsp_url}", settings.rtsp_url) for part in raw]
    ffmpeg = ffmpeg_exe or shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("缺少命令: ffmpeg；请安装/加入 PATH 或用 PURRWATCH_PI_FFMPEG_CMD 指定")
    # Exact verified legacy FFmpeg push args (TCP, copy H264, progress pipe:1, stats period 1s).
    return [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "warning",
        "-nostats",
        "-progress",
        "pipe:1",
        "-stats_period",
        "1",
        "-f",
        "h264",
        "-r",
        "30",
        "-i",
        "pipe:0",
        "-c:v",
        "copy",
        "-f",
        "rtsp",
        "-rtsp_transport",
        "tcp",
        settings.rtsp_url,
    ]


def build_worker_command(settings: PiSettings, runtime_config: Path) -> list[str]:
    if settings.runtime_src is None:
        raise RuntimeError("未定位到 pi_runtime 源码目录（可通过 PURRWATCH_PI_RUNTIME_SRC 指定）")
    if settings.model_dir is None:
        raise RuntimeError("未定位到通过 SHA256 校验的 NCNN 640 模型目录（可通过 PURRWATCH_PI_MODEL_DIR 指定）")
    command = [
        settings.python_executable,
        "-u",
        str(Path(__file__).resolve().with_name("pi_worker.py")),
        "--config",
        str(runtime_config),
        "--runtime-src",
        str(settings.runtime_src),
        "--model-dir",
        str(settings.model_dir),
        "--threads",
        str(settings.threads),
        "--display",
        settings.display_mode,
        "--framebuffer",
        settings.framebuffer_device,
        "--progress-file",
        str(settings.runtime_dir / "ai_progress.json"),
    ]
    if settings.dry_run:
        command.append("--dry-run")
    if settings.jsonl_path:
        command.extend(["--jsonl", settings.jsonl_path])
    return command


class HeartbeatWorker(threading.Thread):
    """Camera heartbeat loop that waits/retries when Windows Backend is not up."""

    def __init__(
        self,
        settings: PiSettings,
        stop_event: threading.Event,
        *,
        state_callback=None,
        request_fn=None,
        stream_ok_fn=None,
    ) -> None:
        super().__init__(name="camera-heartbeat", daemon=True)
        self.settings = settings
        self.stop_event = stop_event
        self.state_callback = state_callback or (lambda _state: None)
        self.request_fn = request_fn or _http_json
        self.stream_ok_fn = stream_ok_fn
        self._token = settings.token
        self.sent = 0
        self.last_ok_monotonic: float | None = None
        self.last_ok_wall: float | None = None
        self.last_error = ""
        self.wait_seconds = min(5.0, max(1.0, settings.heartbeat_interval))

    def _login(self) -> bool:
        if not (self.settings.username and self.settings.password):
            return False
        try:
            status, body = self.request_fn(
                "POST",
                f"{self.settings.api_base.rstrip('/')}/api/auth/login",
                {"username": self.settings.username, "password": self.settings.password},
                None,
                5.0,
            )
            token = body.get("access_token") if isinstance(body, dict) else None
            if status == 200 and token:
                self._token = str(token)
                return True
        except Exception as exc:  # noqa: BLE001
            self.last_error = f"login error: {redact_text(exc)}"
        return False

    def step(self) -> bool:
        """One heartbeat attempt; returns True on success.

        Legacy compatibility: only send online heartbeat when the camera+FFmpeg stream
        is alive and its progress (frame/out_time_us) is advancing.
        """
        if self.stream_ok_fn is not None and not self.stream_ok_fn():
            self.last_error = "stream unhealthy; heartbeat skipped"
            return False
        if not self._token and not self._login():
            self.last_error = self.last_error or "缺少 token 或后端暂不可用，等待重试"
            return False
        quoted = urllib.parse.quote(self.settings.camera_id, safe="")
        url = f"{self.settings.api_base.rstrip('/')}/api/cameras/{quoted}/heartbeat"
        payload = {"online": True, "ts_ms": int(time.time() * 1000)}
        try:
            status, body = self.request_fn("POST", url, payload, self._token, 5.0)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403) or (self.settings.username and self.settings.password):
                self._token = ""
            self.last_error = f"heartbeat HTTP {exc.code}"
            return False
        except Exception as exc:  # noqa: BLE001
            if self.settings.username and self.settings.password:
                self._token = ""
            self.last_error = f"heartbeat error: {redact_text(exc)}"
            return False
        if status in (401, 403):
            self._token = ""
            self.last_error = f"heartbeat HTTP {status}"
            return False
        if 200 <= status < 300:
            self.sent += 1
            self.last_ok_monotonic = time.monotonic()
            self.last_ok_wall = time.time()
            self.last_error = ""
            return True
        if self.settings.username and self.settings.password:
            self._token = ""
        self.last_error = f"heartbeat HTTP {status}"
        return False

    def run(self) -> None:
        while not self.stop_event.is_set():
            ok = self.step()
            self.state_callback(
                {
                    "ok": ok,
                    "sent": self.sent,
                    "last_ok_monotonic": self.last_ok_monotonic,
                    "last_ok_wall": self.last_ok_wall,
                    "last_error": redact_text(self.last_error),
                    "token_present": bool(self._token),
                }
            )
            wait = self.settings.heartbeat_interval if ok else self.wait_seconds
            if self.stop_event.wait(wait):
                return


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any],
    token: str | None = None,
    timeout: float = 5.0,
) -> tuple[int, dict[str, Any]]:
    headers = {"Content-Type": "application/json; charset=utf-8", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", errors="replace")
            return int(response.status), (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            body = {}
        return int(exc.code), body


class PublisherProcess:
    """Owns camera capture and FFmpeg publish child processes; parses ffmpeg progress."""

    def __init__(
        self,
        camera_cmd: list[str],
        ffmpeg_cmd: list[str],
        *,
        log_dir: Path,
        progress_timeout_s: float = 8.0,
        startup_grace_s: float = 25.0,
    ) -> None:
        self.camera_cmd = camera_cmd
        self.ffmpeg_cmd = ffmpeg_cmd
        self.log_dir = log_dir
        self.progress = Progress()
        self.progress_timeout_s = progress_timeout_s
        self.startup_grace_s = startup_grace_s
        self.camera: subprocess.Popen | None = None
        self.ffmpeg: subprocess.Popen | None = None
        self.started_at: float | None = None
        self._reader_thread: threading.Thread | None = None
        self._log_handles: list[Any] = []

    def start(self) -> None:
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self.progress = Progress()
        cam_log = (self.log_dir / "camera.log").open("ab")
        ff_log = (self.log_dir / "ffmpeg.log").open("ab")
        self._log_handles = [cam_log, ff_log]
        try:
            self.camera = subprocess.Popen(
                self.camera_cmd,
                stdout=subprocess.PIPE,
                stderr=cam_log,
                stdin=subprocess.DEVNULL,
            )
            if self.camera.stdout is None:
                raise RuntimeError("camera process stdout pipe unavailable")
            self.ffmpeg = subprocess.Popen(
                self.ffmpeg_cmd,
                stdin=self.camera.stdout,
                stdout=subprocess.PIPE,
                stderr=ff_log,
                text=True,
                bufsize=1,
            )
        except Exception:
            self.stop()
            raise
        # Parent closes its copy of camera stdout so camera gets SIGPIPE if ffmpeg exits.
        self.camera.stdout.close()
        self.started_at = time.monotonic()
        self._reader_thread = threading.Thread(target=self._read_progress, name="ffmpeg-progress", daemon=True)
        self._reader_thread.start()

    def _read_progress(self) -> None:
        assert self.ffmpeg is not None and self.ffmpeg.stdout is not None
        try:
            for line in self.ffmpeg.stdout:
                self.progress.update(line.strip())
        except (OSError, ValueError):
            return

    def alive(self) -> bool:
        return bool(
            self.camera is not None
            and self.ffmpeg is not None
            and self.camera.poll() is None
            and self.ffmpeg.poll() is None
        )

    def progress_healthy(self, *, now: float | None = None) -> bool:
        """Legacy stream_healthy: both processes alive AND progress age < timeout (8s)."""
        timestamp = time.monotonic() if now is None else now
        if not self.alive():
            return False
        return self.progress.healthy(now=timestamp, timeout_s=self.progress_timeout_s)

    def healthy(self, *, now: float | None = None) -> bool:
        return self.progress_healthy(now=now)

    def should_restart(self, *, now: float | None = None) -> bool:
        """Legacy restart rule: process dead, or >25s since start and still not progressing."""
        timestamp = time.monotonic() if now is None else now
        if not self.alive():
            return True
        if self.started_at is not None and timestamp - self.started_at > self.startup_grace_s:
            return not self.progress_healthy(now=timestamp)
        return False

    def stop(self) -> None:
        for proc in (self.ffmpeg, self.camera):
            if proc is None:
                continue
            if proc.poll() is None:
                try:
                    proc.terminate()
                except OSError:
                    pass
        deadline = time.monotonic() + 5.0
        for proc in (self.ffmpeg, self.camera):
            if proc is None:
                continue
            remaining = max(0.0, deadline - time.monotonic())
            try:
                proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                try:
                    proc.kill()
                except OSError:
                    pass
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    pass
        for handle in self._log_handles:
            try:
                handle.close()
            except OSError:
                pass
        self._log_handles = []
        self.camera = None
        self.ffmpeg = None


def detect_conflicts(
    *,
    proc_root: Path = Path("/proc"),
    which=shutil.which,
    run_cmd=None,
    framebuffer_device: str = "/dev/fb0",
) -> list[str]:
    """Read-only check for old purrwatch camera/LCD/services to avoid simultaneous runs."""
    conflicts: list[str] = []
    if which("systemctl"):
        runner = run_cmd or _run_cmd
        try:
            code, _out, _err = runner(["systemctl", "--user", "is-active", "purrwatch-visual.service"], timeout=5)
            if code == 0:
                conflicts.append("旧用户级服务 purrwatch-visual.service 正在运行")
        except Exception:  # noqa: BLE001
            pass
    if proc_root.exists():
        needles = ("purrwatch_service.py", "purrwatch-launcher", "purrwatch_p1_scope_edge")
        own_pid = os.getpid()
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            try:
                cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace")
            except OSError:
                continue
            cwd = ""
            try:
                cwd = os.readlink(entry / "cwd")
            except OSError:
                cwd = ""
            # Exclude our own portable launcher/worker; match old launcher path/worker name or old edge dir.
            is_own = (
                "pi_launcher.py" in cmdline
                or "scripts/portable/pi_worker.py" in cmdline
                or "portable_cli.py" in cmdline
            )
            if not is_own and (any(needle in cmdline for needle in needles) or "purrwatch-launcher" in cwd):
                conflicts.append(f"检测到旧版 purrwatch 进程 PID {pid}: {redact_text(cmdline[:120])}")
                continue
            # Legacy start refused when any rpicam-vid process existed (camera can only be owned by one process).
            if not is_own and ("rpicam-vid" in cmdline or "libcamera-vid" in cmdline):
                conflicts.append(f"检测到已有摄像头采集进程 PID {pid}: {redact_text(cmdline[:120])}")
                continue
            # Detect any other process holding the LCD framebuffer (new/old cannot share LCD).
            if framebuffer_device and pid != own_pid:
                fd_dir = entry / "fd"
                try:
                    for fd in fd_dir.iterdir():
                        try:
                            target = os.readlink(fd)
                        except OSError:
                            continue
                        if target == framebuffer_device:
                            conflicts.append(f"检测到进程 PID {pid} 正在占用 LCD {framebuffer_device}")
                            break
                except OSError:
                    pass
    return conflicts


def _run_cmd(command: list[str], *, timeout: float) -> tuple[int, str, str]:
    result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    return result.returncode, result.stdout, result.stderr


def is_our_launcher_process(pid: int, *, proc_root: Path = Path("/proc")) -> bool:
    cmdline_path = proc_root / str(pid) / "cmdline"
    if not cmdline_path.is_file():
        return False
    try:
        cmdline = cmdline_path.read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace")
    except OSError:
        return False
    return "pi_launcher.py" in cmdline and " run" in cmdline


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        # Windows only supports checking via tasklist in this portable module.
        try:
            result = subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True, timeout=5)
            return str(pid) in result.stdout
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _write_state(settings: PiSettings, state: dict[str, Any]) -> None:
    target = settings.runtime_dir / "state.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(redact_mapping(state), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(target)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--root", type=Path, default=None, help="项目根目录（默认自动定位）")
    common.add_argument("--config", default=None, help="AI YAML 配置（默认 deploy/portable/pi/pi_cam_bowls.yaml）")
    common.add_argument("--runtime-src", default=None, help="已有 pi_runtime 源码目录")
    common.add_argument("--model-dir", default=None, help="已有 NCNN 640 模型目录")
    common.add_argument("--local-json", default=None, help="复用现有 local.json 路径")
    common.add_argument("--camera-id", default=None)
    common.add_argument("--host", default=None, help="Windows IPv4（旧 local.json host 字段）")
    common.add_argument("--api-port", type=int, default=None, help="Windows Backend API 端口（旧 local.json api_port）")
    common.add_argument(
        "--rtsp-port", type=int, default=None, help="Windows MediaMTX RTSP 端口（旧 local.json rtsp_port）"
    )
    common.add_argument("--mqtt-host", default=None)
    common.add_argument("--mqtt-port", type=int, default=None)
    common.add_argument("--api-base", default=None)
    common.add_argument("--rtsp-url", default=None)
    common.add_argument("--framebuffer", default=None)
    common.add_argument("--display", choices=["auto", "on", "off"], default=None)
    common.add_argument("--threads", type=int, choices=range(1, 5), default=None)
    common.add_argument("--infer-fps", type=float, default=None, help="推理 FPS（默认 2.0，与旧实机 launcher 一致）")
    common.add_argument(
        "--event-profile",
        choices=["legacy_test", "behavior_a", "config"],
        default=None,
        help="默认 behavior_a=仅关闭 feeding/zone_intrusion，保留正式配置的纯视觉异常；"
        "legacy_test=显式调试模式（关闭全部 AI anomalies）；config=完全沿用 YAML",
    )
    common.add_argument("--dry-run", action="store_true", default=None)
    common.add_argument("--jsonl", default=None)
    common.add_argument("--heartbeat-interval", type=float, default=None)
    common.add_argument("--progress-timeout", type=float, default=None)
    common.add_argument("--camera-command", default=None)
    common.add_argument("--ffmpeg-command", default=None)

    parser = argparse.ArgumentParser(description="PurrWatch portable Raspberry Pi launcher")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("run", parents=[common], help="前台运行（systemd 使用）")
    sub.add_parser("start", parents=[common], help="后台启动（SSH 断开后继续）")
    sub.add_parser("stop", parents=[common], help="停止本便携 launcher（只认 pidfile+cmdline，不杀无关进程）")
    sub.add_parser("status", parents=[common], help="状态查询")
    sub.add_parser("show-config", parents=[common], help="显示配置优先级解析结果（脱敏）")
    return parser


def _cli_mapping(args: argparse.Namespace) -> dict[str, Any]:
    mapping: dict[str, Any] = {}
    for key, attr in (
        ("config_path", "config"),
        ("runtime_src", "runtime_src"),
        ("model_dir", "model_dir"),
        ("local_json", "local_json"),
        ("camera_id", "camera_id"),
        ("host", "host"),
        ("api_port", "api_port"),
        ("rtsp_port", "rtsp_port"),
        ("mqtt_host", "mqtt_host"),
        ("mqtt_port", "mqtt_port"),
        ("api_base", "api_base"),
        ("rtsp_url", "rtsp_url"),
        ("framebuffer", "framebuffer"),
        ("display_mode", "display"),
        ("threads", "threads"),
        ("infer_fps", "infer_fps"),
        ("event_profile", "event_profile"),
        ("dry_run", "dry_run"),
        ("jsonl_path", "jsonl"),
        ("heartbeat_interval", "heartbeat_interval"),
        ("progress_timeout", "progress_timeout"),
        ("camera_command", "camera_command"),
        ("ffmpeg_command", "ffmpeg_command"),
    ):
        value = getattr(args, attr, None)
        if value is not None and value != "":
            mapping[key] = value
    return mapping


def _settings_for_args(args: argparse.Namespace) -> PiSettings:
    root = Path(args.root).resolve() if args.root else find_project_root(env=os.environ)
    return resolve_pi_settings(root, cli=_cli_mapping(args), env=os.environ, local_json_path=args.local_json)


def _pidfile(settings: PiSettings) -> Path:
    return settings.runtime_dir / "launcher.pid"


def _start(settings: PiSettings, argv: list[str]) -> int:
    pidfile = _pidfile(settings)
    if pidfile.is_file():
        try:
            pid = int(pidfile.read_text(encoding="utf-8").strip())
        except ValueError:
            pid = 0
        if _pid_alive(pid):
            print(f"PurrWatch portable launcher 已在运行 (PID {pid})")
            return 1
    conflicts = detect_conflicts(framebuffer_device=settings.framebuffer_device)
    if conflicts:
        print("启动被拒绝：检测到冲突，请先停止旧版本（不允许同时占用摄像头/LCD/推流路径）：")
        for item in conflicts:
            print(f"  - {item}")
        return 3
    settings.runtime_dir.mkdir(parents=True, exist_ok=True)
    log_path = settings.runtime_dir / "launcher.log"
    log_handle = log_path.open("ab")
    cmd = [settings.python_executable, "-u", str(Path(__file__).resolve()), "run", *argv]
    kwargs: dict[str, Any] = {"stdout": log_handle, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL}
    if os.name != "nt":
        kwargs["start_new_session"] = True
    process = subprocess.Popen(cmd, **kwargs)
    log_handle.close()
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline:
        if process.poll() is not None:
            print(f"启动失败，退出码 {process.returncode}；查看日志 {log_path}")
            return 1
        if pidfile.is_file() and int(pidfile.read_text(encoding="utf-8").strip() or "0") == process.pid:
            print(f"PurrWatch portable launcher 已启动 (PID {process.pid})，日志: {log_path}")
            return 0
        time.sleep(0.1)
    print(f"已提交后台启动 (PID {process.pid})，日志: {log_path}")
    return 0


def _stop(settings: PiSettings) -> int:
    pidfile = _pidfile(settings)
    if not pidfile.is_file():
        print("未找到 pidfile，便携 launcher 未运行")
        return 0
    try:
        pid = int(pidfile.read_text(encoding="utf-8").strip())
    except ValueError:
        pidfile.unlink(missing_ok=True)
        print("pidfile 内容无效，已清理")
        return 1
    if not _pid_alive(pid):
        pidfile.unlink(missing_ok=True)
        print(f"进程 {pid} 已不存在，清理 pidfile")
        return 0
    if os.name != "nt" and not is_our_launcher_process(pid):
        print(f"拒绝停止 PID {pid}：命令行不是本便携 pi_launcher.py，避免误杀无关进程")
        return 3
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as exc:
        print(f"发送停止信号失败: {exc}")
        return 1
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            pidfile.unlink(missing_ok=True)
            print(f"已停止 PID {pid}")
            return 0
        time.sleep(0.2)
    if os.name != "nt" and is_our_launcher_process(pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
        time.sleep(0.5)
    pidfile.unlink(missing_ok=True)
    print(f"停止 PID {pid}（超时后强制结束已确认属于本 launcher 的进程）")
    return 0


def _status(settings: PiSettings) -> int:
    pidfile = _pidfile(settings)
    state = _read_json(settings.runtime_dir / "state.json")
    pid = 0
    if pidfile.is_file():
        try:
            pid = int(pidfile.read_text(encoding="utf-8").strip())
        except ValueError:
            pid = 0
    running = bool(pid and _pid_alive(pid))
    progress = Progress()
    prog_state = state.get("progress") if isinstance(state.get("progress"), dict) else {}
    progress.frame = int(prog_state.get("frame", 0) or 0)
    progress.out_time_us = int(prog_state.get("out_time_us", 0) or 0)
    progress.last_update_monotonic = None
    payload = {
        "running": running,
        "pid": pid if running else None,
        "state": state.get("state"),
        "stream_healthy": state.get("stream_healthy"),
        "camera_pid": state.get("camera_pid"),
        "ffmpeg_pid": state.get("ffmpeg_pid"),
        "ai_pid": state.get("ai_pid"),
        "last_heartbeat_ok": state.get("last_heartbeat_ok"),
        "ai_frames_since_restart": state.get("ai_frames_since_restart"),
        "ai_frame_age_s": state.get("ai_frame_age_s"),
        "camera_id": settings.camera_id,
        "display_mode": settings.display_mode,
        "framebuffer": settings.framebuffer_device,
        "rtsp_url": redact_text(settings.rtsp_url),
        "api_base": redact_text(settings.api_base),
        "progress": state.get("progress", {}),
        "restarts": state.get("restarts", {}),
        "heartbeat": state.get("heartbeat", {}),
        "worker": state.get("worker", {}),
        "updated_at": state.get("updated_at"),
    }
    print(json.dumps(redact_mapping(payload), ensure_ascii=False, indent=2))
    return 0 if running else 1


def _stop_process(proc: subprocess.Popen | None, seconds: float = 5.0) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
    except OSError:
        return
    try:
        proc.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
            proc.wait(timeout=2.0)
        except (OSError, subprocess.TimeoutExpired):
            pass


def _run(settings: PiSettings) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    perm_warning = check_local_json_permissions(settings.local_json_path)
    if perm_warning:
        logger.error("%s", perm_warning)
        return 2
    conflicts = detect_conflicts(framebuffer_device=settings.framebuffer_device)
    if conflicts:
        for item in conflicts:
            logger.error("启动被拒绝：%s", item)
        return 3
    framebuffer_path = Path(settings.framebuffer_device)
    if settings.display_mode == "on" and not (framebuffer_path.exists() and os.access(framebuffer_path, os.W_OK)):
        logger.error("显示模式为 on，但 LCD framebuffer 不存在或不可写: %s", settings.framebuffer_device)
        return 2
    if settings.display_mode != "off" and (not framebuffer_path.exists() or not os.access(framebuffer_path, os.W_OK)):
        logger.warning("LCD framebuffer 不可用/不可写，将使用无屏模式: %s", settings.framebuffer_device)
    if settings.model_dir is None:
        logger.error("未定位到通过 SHA256 校验的 NCNN 640 模型目录（PURRWATCH_PI_MODEL_DIR 或模型清单）")
        return 2
    if settings.runtime_src is None:
        logger.error("未定位到 pi_runtime 源码目录（PURRWATCH_PI_RUNTIME_SRC）")
        return 2
    for required in (
        settings.runtime_src / "pi_runtime" / "tracker_standalone.py",
        settings.runtime_src / "pi_runtime" / "detector_ncnn.py",
    ):
        if not required.is_file():
            logger.error("缺少运行时文件: %s", required)
            return 2
    if not settings.config_path.is_file():
        logger.error("缺少 AI 配置: %s", settings.config_path)
        return 2
    settings.runtime_dir.mkdir(parents=True, exist_ok=True)
    try:
        runtime_config = build_runtime_config(settings)
        camera_cmd = build_camera_command(settings)
        ffmpeg_cmd = build_ffmpeg_publish_command(settings)
        worker_cmd = build_worker_command(settings, runtime_config)
    except Exception as exc:  # noqa: BLE001
        logger.error("预检失败: %s", redact_text(exc))
        return 2
    pidfile = _pidfile(settings)
    pidfile.write_text(str(os.getpid()), encoding="utf-8")
    worker_progress_path = settings.runtime_dir / "ai_progress.json"

    stop_event = threading.Event()

    def _handle_signal(_signum, _frame):
        stop_event.set()

    if threading.current_thread() is threading.main_thread():
        for signal_name in ("SIGTERM", "SIGINT"):
            sig = getattr(signal, signal_name, None)
            if sig is not None:
                try:
                    signal.signal(sig, _handle_signal)
                except (ValueError, OSError):
                    pass

    publisher_holder: dict[str, PublisherProcess | None] = {"publisher": None}

    def stream_is_healthy() -> bool:
        pub = publisher_holder.get("publisher")
        return bool(pub is not None and pub.progress_healthy())

    heartbeat_state: dict[str, Any] = {}
    hb = HeartbeatWorker(
        settings,
        stop_event,
        state_callback=lambda st: heartbeat_state.update(st),
        stream_ok_fn=stream_is_healthy,
    )
    if settings.api_base:
        hb.start()
    else:
        logger.warning("未配置 api_base，跳过摄像头心跳（后续可设置本地连接配置/环境变量）")

    publisher: PublisherProcess | None = None
    worker_proc: subprocess.Popen | None = None
    worker_log_handle = None
    restarts = {"publisher": 0, "worker": 0}
    worker_started_at: float | None = None
    retry_stream_at = 0.0
    retry_ai_at = 0.0
    retry_delay_s = 5.0

    def read_ai_progress() -> dict[str, Any] | None:
        if worker_proc is None or worker_proc.poll() is not None:
            return None
        info = _read_json(worker_progress_path)
        try:
            if int(info.get("pid", -1)) == int(worker_proc.pid):
                monotonic = float(info.get("monotonic", -1))
                if 0 <= monotonic <= time.monotonic():
                    return info
        except (TypeError, ValueError):
            return None
        return None

    def ai_stalled(now: float) -> bool:
        if worker_proc is None or worker_proc.poll() is not None:
            return False
        info = read_ai_progress()
        last = float(info["monotonic"]) if info else (worker_started_at or now)
        return now - last > 60.0

    def stop_worker() -> None:
        nonlocal worker_proc, worker_log_handle, worker_started_at
        _stop_process(worker_proc, 5.0)
        worker_proc = None
        if worker_log_handle is not None:
            try:
                worker_log_handle.close()
            except OSError:
                pass
            worker_log_handle = None
        worker_started_at = None
        worker_progress_path.unlink(missing_ok=True)

    def start_worker() -> None:
        nonlocal worker_proc, worker_log_handle, worker_started_at
        worker_log = settings.runtime_dir / "logs" / "worker.log"
        worker_log.parent.mkdir(parents=True, exist_ok=True)
        worker_log_handle = worker_log.open("ab")
        try:
            worker_proc = subprocess.Popen(
                worker_cmd,
                stdout=worker_log_handle,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                cwd=str(settings.root),
            )
            worker_started_at = time.monotonic()
            restarts["worker"] += 1
            logger.info("已启动 AI worker (PID %s)", worker_proc.pid)
        except Exception as exc:  # noqa: BLE001
            worker_proc = None
            worker_started_at = None
            if worker_log_handle is not None:
                worker_log_handle.close()
                worker_log_handle = None
            logger.error("启动 AI worker 失败: %s", redact_text(exc))

    logger.info(
        "启动便携 Pi launcher: camera=%s rtsp=%s display=%s framebuffer=%s model=%s infer_fps=%s python=%s event_profile=%s",
        settings.camera_id,
        redact_text(settings.rtsp_url),
        settings.display_mode,
        settings.framebuffer_device,
        settings.model_dir,
        settings.infer_fps,
        settings.python_executable,
        settings.event_profile,
    )
    try:
        while not stop_event.is_set():
            now = time.monotonic()
            if publisher is not None:
                failed = not publisher.alive()
                stalled = (
                    publisher.started_at is not None
                    and now - publisher.started_at > publisher.startup_grace_s
                    and not publisher.progress_healthy(now=now)
                )
                if failed or stalled:
                    logger.warning("推流停止或长时间无输出；5秒后重启，不再发送在线心跳")
                    stop_worker()
                    publisher.stop()
                    publisher = None
                    publisher_holder["publisher"] = None
                    retry_stream_at = time.monotonic() + retry_delay_s
            if publisher is None and now >= retry_stream_at:
                candidate = PublisherProcess(
                    camera_cmd,
                    ffmpeg_cmd,
                    log_dir=settings.runtime_dir / "logs",
                    progress_timeout_s=settings.progress_timeout_s,
                )
                try:
                    candidate.start()
                    publisher = candidate
                    publisher_holder["publisher"] = candidate
                    restarts["publisher"] += 1
                    logger.info("已启动摄像头采集 + RTSP 推流")
                except Exception as exc:  # noqa: BLE001
                    candidate.stop()
                    logger.warning("推流启动失败: %s；%.0f秒后重试", redact_text(exc), retry_delay_s)
                    retry_stream_at = time.monotonic() + retry_delay_s
            stream_ok = bool(publisher is not None and publisher.progress_healthy(now=time.monotonic()))
            if stream_ok:
                if worker_proc is not None and worker_proc.poll() is not None:
                    logger.warning("AI 已退出 rc=%s；5秒后重启", worker_proc.returncode)
                    stop_worker()
                    retry_ai_at = time.monotonic() + retry_delay_s
                if worker_proc is not None and ai_stalled(time.monotonic()):
                    logger.warning("AI 超过60秒无新处理帧，重启 AI")
                    stop_worker()
                    retry_ai_at = time.monotonic() + retry_delay_s
                if worker_proc is None and time.monotonic() >= retry_ai_at:
                    worker_progress_path.unlink(missing_ok=True)
                    start_worker()
            ai_info = read_ai_progress()
            ai_frames = None
            ai_frame_age = None
            if ai_info is not None:
                try:
                    ai_frames = int(ai_info.get("frames"))
                    ai_frame_age = round(time.monotonic() - float(ai_info.get("monotonic")), 1)
                except (TypeError, ValueError):
                    ai_frames = None
                    ai_frame_age = None
            state_name = "running" if stream_ok else "waiting_stream"
            state = {
                "status": state_name,
                "state": state_name,
                "pid": os.getpid(),
                "updated": time.time(),
                "updated_at": time.time(),
                "camera_id": settings.camera_id,
                "display_mode": settings.display_mode,
                "framebuffer": settings.framebuffer_device,
                "stream_healthy": stream_ok,
                "camera_pid": publisher.camera.pid if publisher and publisher.alive() else None,
                "ffmpeg_pid": publisher.ffmpeg.pid if publisher and publisher.alive() else None,
                "ai_pid": worker_proc.pid if worker_proc and worker_proc.poll() is None else None,
                "last_heartbeat_ok": heartbeat_state.get("last_ok_wall") or None,
                "ai_frames_since_restart": ai_frames,
                "ai_frame_age_s": ai_frame_age,
                "progress": publisher.progress.as_dict() if publisher else {},
                "progress_healthy": stream_ok,
                "publisher": {
                    "alive": bool(publisher and publisher.alive()),
                    "camera_pid": publisher.camera.pid if publisher and publisher.camera else None,
                    "ffmpeg_pid": publisher.ffmpeg.pid if publisher and publisher.ffmpeg else None,
                },
                "worker": {
                    "alive": bool(worker_proc and worker_proc.poll() is None),
                    "pid": worker_proc.pid if worker_proc else None,
                },
                "heartbeat": {
                    "ok": heartbeat_state.get("ok", False),
                    "sent": heartbeat_state.get("sent", 0),
                    "last_error": heartbeat_state.get("last_error", ""),
                    "token_present": heartbeat_state.get("token_present", False),
                },
                "restarts": restarts,
            }
            try:
                _write_state(settings, state)
            except OSError as exc:
                logger.warning("写状态文件失败: %s", exc)
            stop_event.wait(1.0)
    finally:
        stop_event.set()
        stop_worker()
        if publisher is not None:
            publisher.stop()
            publisher = None
            publisher_holder["publisher"] = None
        if hb.is_alive():
            hb.join(timeout=2.0)
        try:
            _write_state(
                settings,
                {
                    "status": "stopped",
                    "state": "stopped",
                    "pid": None,
                    "updated": time.time(),
                    "updated_at": time.time(),
                    "stream_healthy": False,
                    "camera_pid": None,
                    "ffmpeg_pid": None,
                    "ai_pid": None,
                    "heartbeat": {"ok": False, "sent": heartbeat_state.get("sent", 0), "last_error": "stopped"},
                    "restarts": restarts,
                },
            )
        except OSError:
            pass
        pidfile.unlink(missing_ok=True)
        worker_progress_path.unlink(missing_ok=True)
        logger.info("便携 Pi launcher 已停止")
    return 0


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    parser = _build_parser()
    args = parser.parse_args(raw_argv)
    settings = _settings_for_args(args)
    if args.command == "show-config":
        print(json.dumps(settings.public_dict(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "run":
        return _run(settings)
    if args.command == "start":
        forward: list[str] = []
        for token in raw_argv[1:]:
            if token in {"start"}:
                continue
            forward.append(token)
        # Ensure forwarded args start from command-specific options only (drop duplicate root path handled).
        return _start(settings, forward)
    if args.command == "stop":
        return _stop(settings)
    if args.command == "status":
        return _status(settings)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
