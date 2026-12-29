"""Cross-platform deployment diagnostics with pass/warn/fail/na statuses.

Checks use real protocol probes (MQTT CONNECT, RTSP OPTIONS, HTTP GET) rather than
process-existence checks. Details are redacted before output; passwords/tokens are
never printed.
"""

from __future__ import annotations

import importlib.util
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from .models import verify_models
from .paths import find_project_root, redact_text

STATUS_LABELS = {"pass": "通过", "warn": "警告", "fail": "失败", "na": "不适用"}


@dataclass
class CheckResult:
    name: str
    status: str
    detail: str
    fix: str = ""
    category: str = ""

    def as_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["status_label"] = STATUS_LABELS.get(self.status, self.status)
        payload["detail"] = redact_text(self.detail)
        payload["fix"] = redact_text(self.fix)
        return payload


@dataclass
class DiagnosticContext:
    root: Path = field(default_factory=find_project_root)
    platform: str = "auto"  # windows | pi | auto
    host: str = "127.0.0.1"
    mqtt_host: str = ""
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    backend_url: str = ""
    frontend_url: str = ""
    rtsp_host: str = ""
    rtsp_port: int = 8554
    hls_url: str = ""
    backend_port: int = 8001
    frontend_port: int = 8080
    hls_port: int = 8888
    api_base: str = ""
    camera_id: str = "cam_bowls"
    token: str = ""
    username: str = ""
    password: str = ""
    config_path: str | Path | None = None
    local_json_path: str | Path | None = None
    framebuffer_device: str = "/dev/fb0"
    service_name: str = "purrwatch-portable.service"
    timeout: float = 3.0
    require_ai: bool = False
    require_recording: bool = False
    recording_python: str | None = None

    def resolved_platform(self) -> str:
        if self.platform in {"windows", "pi"}:
            return self.platform
        return "windows" if os.name == "nt" else "pi"


def _default_env() -> Mapping[str, str]:
    return os.environ


def _check(name: str, ok: bool, detail: str, category: str, fix: str = "", *, warn_only: bool = False) -> CheckResult:
    if ok:
        return CheckResult(name, "pass", detail, category=category)
    return CheckResult(name, "warn" if warn_only else "fail", detail, fix, category)


def mqtt_probe(
    host: str,
    port: int,
    *,
    timeout: float = 3.0,
    username: str = "",
    password: str = "",
) -> tuple[bool, str]:
    """Send a real MQTT 3.1.1 CONNECT and verify CONNACK return code 0."""
    client_id = f"purrwatch-diag-{os.getpid()}-{int(time.time())}"
    flags = 0x02  # clean session
    if username:
        flags |= 0x80
    if password:
        flags |= 0x40
    variable_header = b"\x00\x04MQTT\x04" + bytes([flags]) + b"\x00\x3c"
    payload = len(client_id).to_bytes(2, "big") + client_id.encode("utf-8")
    if username:
        encoded = username.encode("utf-8")
        payload += len(encoded).to_bytes(2, "big") + encoded
    if password:
        encoded = password.encode("utf-8")
        payload += len(encoded).to_bytes(2, "big") + encoded
    body = variable_header + payload
    remaining = len(body)
    length_bytes = bytearray()
    while True:
        byte = remaining % 128
        remaining //= 128
        if remaining > 0:
            byte |= 0x80
        length_bytes.append(byte)
        if remaining == 0:
            break
    packet = bytes([0x10, *length_bytes]) + body
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(packet)
            response = sock.recv(4)
    except OSError as exc:
        return False, f"MQTT 连接失败 {host}:{port}: {exc}"
    if len(response) < 4 or response[0] != 0x20:
        return False, f"MQTT CONNACK 无效（{response!r}）"
    code = response[3]
    if code == 0:
        return True, f"MQTT CONNECT/CONNACK 成功（{host}:{port}）"
    names = {
        1: "unacceptable protocol",
        2: "identifier rejected",
        3: "server unavailable",
        4: "bad credentials",
        5: "not authorized",
    }
    return False, f"MQTT 拒绝连接 rc={code} ({names.get(code, 'unknown')})"


def rtsp_probe(host: str, port: int, *, timeout: float = 3.0) -> tuple[bool, str]:
    """Send RTSP OPTIONS and require a RTSP/1.0 response line."""
    request = f"OPTIONS rtsp://{host}:{port}/ RTSP/1.0\r\nCSeq: 1\r\nUser-Agent: PurrWatchDiag\r\n\r\n".encode()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(request)
            response = sock.recv(256)
    except OSError as exc:
        return False, f"RTSP 连接失败 {host}:{port}: {exc}"
    text = response.decode("utf-8", errors="replace")
    first_line = text.splitlines()[0] if text else ""
    if first_line.startswith("RTSP/1.0"):
        return True, f"RTSP OPTIONS 响应: {first_line}"
    return False, f"RTSP 响应不是 RTSP/1.0: {redact_text(first_line or repr(response[:80]))}"


def http_get(
    url: str, *, timeout: float = 3.0, headers: Mapping[str, str] | None = None
) -> tuple[int, str, dict[str, str]]:
    request = urllib.request.Request(url, headers={"Accept": "*/*", **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
            return int(response.status), body, dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        return int(exc.code), body, dict(exc.headers.items()) if exc.headers else {}


def tcp_probe(host: str, port: int, *, timeout: float = 3.0) -> tuple[bool, str]:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True, f"{host}:{port} 可连接"
    except OSError as exc:
        return False, f"{host}:{port} 不可连接: {exc}"


def _module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


RECORDING_TOOLS = ("ffmpeg", "ffprobe")


def find_ffmpeg_tool(
    name: str,
    *,
    which: Callable[[str], str | None] = shutil.which,
    env: Mapping[str, str] | None = None,
) -> str | None:
    """Locate ffmpeg/ffprobe: PATH first, then WinGet user-scope package dir.

    The WinGet fallback mirrors scripts/media_pipeline.py so diagnostics match the
    environment that actually runs the recording script after a user-scope install.
    """
    found = which(name)
    if found:
        return found
    env_map = os.environ if env is None else env
    local = str(env_map.get("LOCALAPPDATA") or "")
    if local:
        packages = Path(local) / "Microsoft" / "WinGet" / "Packages"
        for candidate in sorted(packages.glob(f"Gyan.FFmpeg_*/ffmpeg-*/bin/{name}.exe")):
            if candidate.exists():
                return str(candidate)
    return None


def resolve_recording_storage_dir(root: Path, *, env: Mapping[str, str] | None = None) -> Path:
    """Resolve the recordings directory using backend-compatible PURRWATCH_STORAGE_DIR."""
    env_map = os.environ if env is None else env
    raw = str(env_map.get("PURRWATCH_STORAGE_DIR") or "").strip()
    storage = Path(root) / "storage"
    if raw:
        candidate = Path(raw).expanduser()
        storage = candidate if candidate.is_absolute() else Path(root) / candidate
    return storage / "recordings"


def check_recording_tools(
    *,
    require_recording: bool = False,
    which: Callable[[str], str | None] = shutil.which,
    env: Mapping[str, str] | None = None,
) -> CheckResult:
    missing: list[str] = []
    found: list[str] = []
    not_on_path: list[str] = []
    for name in RECORDING_TOOLS:
        on_path = which(name)
        path = on_path or find_ffmpeg_tool(name, which=lambda _n: None, env=env)
        if path:
            found.append(f"{name}={path}")
            if not on_path:
                not_on_path.append(name)
        else:
            missing.append(name)
    if not missing:
        detail = "已安装: " + ", ".join(found)
        if not_on_path:
            detail += (
                f"（{', '.join(not_on_path)} 不在当前 PATH，media_pipeline 走 WinGet 目录兜底；建议重开终端刷新 PATH）"
            )
        return CheckResult("录像依赖 FFmpeg/ffprobe", "pass", detail, category="recording")
    detail = f"缺少: {', '.join(missing)}" + (f"；已找到: {', '.join(found)}" if found else "")
    fix = (
        "在普通（非管理员）PowerShell 运行 deploy/portable/windows/install.ps1 -WithRecording，"
        "安装后关闭并重开终端刷新 PATH；或手动安装 FFmpeg/ffprobe 并加入 PATH"
    )
    return CheckResult(
        "录像依赖 FFmpeg/ffprobe",
        "fail" if require_recording else "warn",
        detail,
        fix,
        "recording",
    )


def _interpreter_has_module(
    python_path: str,
    module: str,
    module_present: Callable[[str], bool] | None = None,
) -> bool:
    """Check a module in the exact interpreter that will run the recording script."""
    if module_present is not None:
        try:
            return bool(module_present(module))
        except Exception:  # noqa: BLE001
            return False
    try:
        if Path(python_path).resolve() == Path(sys.executable).resolve():
            return _module_present(module)
    except OSError:
        pass
    code = "import importlib.util,sys;sys.exit(0 if importlib.util.find_spec(sys.argv[1]) is not None else 1)"
    try:
        proc = subprocess.run(
            [python_path, "-c", code, module],
            capture_output=True,
            timeout=15,
            check=False,
        )
        return proc.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def check_recording_httpx(
    *,
    require_recording: bool = False,
    module_present: Callable[[str], bool] | None = None,
    python_executable: str | None = None,
) -> CheckResult:
    python_path = python_executable or sys.executable
    present = _interpreter_has_module(python_path, "httpx", module_present)
    if present:
        return CheckResult(
            "录像登记依赖 httpx",
            "pass",
            f"已安装（实际执行录像脚本的 Python: {python_path}）",
            category="recording",
        )
    fix = (
        "运行 deploy/portable/windows/install.ps1 -WithRecording"
        "（按 scripts/requirements.txt 将 httpx 安装到该 Python 环境），"
        f'或执行 "{python_path}" -m pip install -r scripts/requirements.txt'
    )
    return CheckResult(
        "录像登记依赖 httpx",
        "fail" if require_recording else "warn",
        f"缺少 httpx（数据库 POST /api/recordings 登记需要；Python: {python_path}）",
        fix,
        "recording",
    )


def check_recording_storage(
    root: Path,
    *,
    require_recording: bool = False,
    env: Mapping[str, str] | None = None,
    target_dir: str | Path | None = None,
) -> CheckResult:
    target = Path(target_dir) if target_dir is not None else resolve_recording_storage_dir(Path(root), env=env)
    probe: Path | None = None
    try:
        target.mkdir(parents=True, exist_ok=True)
        if not target.is_dir():
            raise OSError("不是目录")
        probe = target / f".purrwatch_write_check_{os.getpid()}_{time.time_ns()}.tmp"
        probe.write_bytes(b"ok")
        probe.unlink()
        probe = None
        return CheckResult("录像存储目录可写性", "pass", f"可写: {target}", category="recording")
    except OSError as exc:
        return CheckResult(
            "录像存储目录可写性",
            "fail" if require_recording else "warn",
            f"不可写或无法创建: {target} ({exc})",
            "检查 storage 挂载/目录权限，确保与 Backend 的 PURRWATCH_STORAGE_DIR 为同一本地 storage 目录",
            "recording",
        )
    finally:
        if probe is not None:
            try:
                probe.unlink()
            except OSError:
                pass


def check_recording_dependencies(
    root: Path,
    *,
    require_recording: bool = False,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
    module_present: Callable[[str], bool] | None = None,
    python_executable: str | None = None,
    storage_dir: str | Path | None = None,
) -> list[CheckResult]:
    """Optional recording dependency checks (warn by default, fail when recording is required)."""
    return [
        check_recording_tools(require_recording=require_recording, which=which, env=env),
        check_recording_httpx(
            require_recording=require_recording,
            module_present=module_present,
            python_executable=python_executable,
        ),
        check_recording_storage(
            root,
            require_recording=require_recording,
            env=env,
            target_dir=storage_dir,
        ),
    ]


def check_python_environment(platform_name: str, *, require_ai: bool = False) -> list[CheckResult]:
    results: list[CheckResult] = []
    version = platform.python_version()
    major_minor = tuple(int(part) for part in version.split(".")[:2])
    results.append(
        _check(
            "Python 版本",
            major_minor >= (3, 11),
            f"Python {version} ({sys.executable})",
            "python",
            "安装 Python 3.11+（推荐 3.13）",
        )
    )
    if platform_name == "windows":
        backend_mods = ["fastapi", "uvicorn", "sqlalchemy", "pydantic", "httpx", "paho.mqtt.client", "pytest"]
        missing = [name for name in backend_mods if not _module_present(name)]
        results.append(
            _check(
                "Backend 依赖",
                not missing,
                "已安装" if not missing else f"缺少模块: {', '.join(missing)}",
                "python",
                "运行 deploy/portable/windows/install.ps1 安装后端依赖",
            )
        )
        ai_mods = ["torch", "ultralytics", "cv2", "numpy", "yaml", "paho.mqtt.client"]
        ai_python = str(os.environ.get("PURRWATCH_AI_PYTHON") or "").strip()
        if ai_python and Path(ai_python).is_file() and Path(ai_python).resolve() != Path(sys.executable).resolve():
            code = (
                "import importlib.util,sys;"
                "mods=sys.argv[1:];"
                "missing=[m for m in mods if importlib.util.find_spec(m) is None];"
                "print(','.join(missing));"
                "sys.exit(1 if missing else 0)"
            )
            try:
                proc = subprocess.run(
                    [ai_python, "-c", code, *ai_mods],
                    capture_output=True,
                    text=True,
                    timeout=30,
                    check=False,
                )
                missing_ai = (
                    [item for item in (proc.stdout or "").strip().split(",") if item] if proc.returncode else []
                )
                ai_detail = (
                    f"已安装（复用 PURRWATCH_AI_PYTHON={ai_python}）"
                    if not missing_ai
                    else f"缺少模块: {', '.join(missing_ai)} ({ai_python})"
                )
            except Exception as exc:  # noqa: BLE001
                missing_ai = ["无法检测"]
                ai_detail = f"检测 PURRWATCH_AI_PYTHON 失败: {exc}"
        else:
            missing_ai = [name for name in ai_mods if not _module_present(name)]
            ai_detail = "已安装" if not missing_ai else f"缺少模块: {', '.join(missing_ai)}"
        results.append(
            _check(
                "桌面 AI 依赖",
                not missing_ai,
                ai_detail,
                "python",
                "设置 PURRWATCH_AI_PYTHON 指向已有 PyTorch/Ultralytics 环境，或安装 ai-service/requirements-heavy.txt",
                warn_only=not require_ai,
            )
        )
        results.append(
            _check(
                "Node/npm 运行环境",
                bool(shutil.which("node")) and bool(shutil.which("npm")),
                f"node={shutil.which('node') or '未找到'}, npm={shutil.which('npm') or '未找到'}",
                "python",
                "安装 Node.js 20+ / npm 后重开终端",
                warn_only=True,
            )
        )
    else:
        pi_mods = ["cv2", "numpy", "yaml", "paho.mqtt.client", "ncnn"]
        missing_pi = [name for name in pi_mods if not _module_present(name)]
        results.append(
            _check(
                "树莓派运行时依赖",
                not missing_pi,
                "已安装"
                if not missing_pi
                else f"缺少模块: {', '.join(missing_pi)}（应复用 ~/purrwatch_pi_runtime/.venv）",
                "python",
                "使用 ~/purrwatch_pi_runtime/.venv 的 Python 运行，不重新安装系统依赖",
            )
        )
        results.append(
            CheckResult(
                "桌面 Backend 依赖",
                "na",
                "树莓派不运行 Backend/Frontend，Backend 在 Windows 侧运行",
                category="python",
            )
        )
    return results


def check_models_diagnostics(
    root: Path,
    platform_name: str,
    *,
    env: Mapping[str, str] | None = None,
    require_ai: bool = False,
) -> list[CheckResult]:
    results: list[CheckResult] = []
    try:
        checks = verify_models(root, env=env)
    except Exception as exc:  # noqa: BLE001
        return [
            CheckResult(
                "模型清单", "fail", f"读取模型清单失败: {exc}", "检查 deploy/portable/model_manifest.json", "model"
            )
        ]
    for item in checks:
        applicable = (item.model_id.startswith("desktop_") and platform_name == "windows") or (
            item.model_id.startswith("pi_") and platform_name == "pi"
        )
        if not applicable:
            status = "na"
            detail = f"当前平台不主用 {item.model_id}（{STATUS_LABELS['na']}）" + (
                f"；检测到: {item.path}" if item.path else ""
            )
        else:
            status = item.status
            detail = item.detail
            if status != "pass" and not require_ai and platform_name == "windows":
                status = "warn"
        results.append(
            CheckResult(
                f"模型 {item.model_id}",
                status,
                detail,
                "按 docs/P1_1_PORTABLE_DEPLOYMENT.md 部署模型或设置 PURRWATCH_*_MODEL/WEIGHTS 环境变量",
                "model",
            )
        )
    return results


def check_config_yaml(path: str | Path | None, *, root: Path) -> list[CheckResult]:
    results: list[CheckResult] = []
    if path is None:
        candidate = root / "ai-service" / "configs" / "p1_cam_bowls.yaml"
        path = candidate if candidate.is_file() else None
    if path is None:
        return [CheckResult("AI 配置文件", "warn", "未指定 AI YAML 配置", "传入 --config 或使用模板", "config")]
    target = Path(path)
    if not target.is_absolute():
        target = (root / target).resolve()
    if not target.is_file():
        return [
            CheckResult(
                "AI 配置文件",
                "fail",
                f"文件不存在: {target}",
                "复制 ai-service/configs/p1_cam_bowls.yaml 为本地配置",
                "config",
            )
        ]
    try:
        import yaml

        data = yaml.safe_load(target.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [CheckResult("AI 配置文件", "fail", f"YAML 解析失败: {exc}", "检查缩进/语法", "config")]
    if not isinstance(data, dict):
        return [CheckResult("AI 配置文件", "fail", "YAML 根节点不是映射", "检查配置", "config")]
    missing = [key for key in ("camera_id", "source", "source_type", "model", "inference", "mqtt") if key not in data]
    if missing:
        results.append(
            CheckResult(
                "AI 配置文件",
                "fail",
                f"缺少字段: {', '.join(missing)}",
                "参考 ai-service/configs/p1_cam_bowls.yaml",
                "config",
            )
        )
    else:
        results.append(CheckResult("AI 配置文件", "pass", f"YAML 有效: {target}", category="config"))
    feeding_enabled = bool(((data.get("feeding") or {}).get("enabled")))
    zone_intrusion = bool((((data.get("anomalies") or {}).get("zone_intrusion")) or {}).get("enabled"))
    identity_enabled = bool(((data.get("identity") or {}).get("enabled")))
    if feeding_enabled or zone_intrusion:
        results.append(
            CheckResult(
                "行为 A 配置",
                "warn",
                f"feeding.enabled={feeding_enabled}, anomalies.zone_intrusion.enabled={zone_intrusion}；"
                "与后台联调时应保持 false，避免重复事件",
                "保持行为 A 默认配置（仅在离线纯视觉实验时启用）",
                "config",
            )
        )
    else:
        results.append(
            CheckResult(
                "行为 A 配置",
                "pass",
                "feeding/zone_intrusion 的 AI event 已关闭（仅发 zone/tracking）",
                category="config",
            )
        )
    if identity_enabled:
        results.append(
            CheckResult(
                "个体身份识别",
                "warn",
                "identity.enabled=true；P1 默认应关闭个体身份识别",
                "设 identity.enabled=false",
                "config",
            )
        )
    else:
        results.append(CheckResult("个体身份识别", "pass", "identity.enabled=false（P1 默认关闭）", category="config"))
    return results


def check_local_json(path: str | Path | None) -> list[CheckResult]:
    if path is None:
        return [
            CheckResult(
                "本地连接配置 local.json", "na", "未指定 local.json（可选，复用现有配置时自动读取）", category="config"
            )
        ]
    target = Path(path).expanduser()
    if not target.is_file():
        return [
            CheckResult(
                "本地连接配置 local.json",
                "warn",
                f"未找到: {target}",
                "使用现有 local.json 或通过环境变量传入连接参数",
                "config",
            )
        ]
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return [
            CheckResult("本地连接配置 local.json", "fail", f"JSON 解析失败: {exc}", "检查 local.json 格式", "config")
        ]
    if not isinstance(data, dict):
        return [CheckResult("本地连接配置 local.json", "fail", "根节点不是对象", "检查 local.json 格式", "config")]
    results = [
        CheckResult(
            "本地连接配置 local.json",
            "pass",
            f"JSON 有效（{len(data)} 个顶层字段，内容不打印）: {target}",
            category="config",
        )
    ]
    if os.name != "nt":
        try:
            mode = target.stat().st_mode & 0o777
            if mode & 0o077:
                results.append(
                    CheckResult(
                        "本地配置权限",
                        "warn",
                        f"local.json 权限过宽（{oct(mode)}），旧 launcher 要求 0600",
                        "chmod 600 local.json（不输出文件内容）",
                        "config",
                    )
                )
        except OSError:
            pass
    return results


def check_network(host: str, port: int, *, timeout: float = 3.0) -> list[CheckResult]:
    results: list[CheckResult] = []
    try:
        infos = socket.getaddrinfo(host, None, socket.AF_INET)
        ips = sorted({info[4][0] for info in infos})
        results.append(CheckResult("IP 地址解析", "pass", f"{host} -> {', '.join(ips)}", category="network"))
    except OSError as exc:
        results.append(CheckResult("IP 地址解析", "fail", f"{host} 无法解析: {exc}", "检查主机名/IP 配置", "network"))
        return results
    try:
        hostname_ips = sorted({info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)})
    except OSError:
        hostname_ips = []
    results.append(
        CheckResult(
            "本机 IPv4 地址",
            "pass" if hostname_ips else "warn",
            ", ".join(hostname_ips) if hostname_ips else "未获取到本机 IPv4（可能仅有回环或虚拟网卡）",
            category="network",
        )
    )
    ok, detail = tcp_probe(host, port, timeout=timeout)
    results.append(
        CheckResult(
            f"网络连接 {host}:{port}",
            "pass" if ok else "warn",
            detail,
            "" if ok else "若目标服务尚未启动，先启动对应服务；检查 IP、端口与防火墙",
            "network",
        )
    )
    return results


def check_mqtt_service(
    host: str,
    port: int,
    *,
    username: str = "",
    password: str = "",
    timeout: float = 3.0,
    probe: Callable[..., tuple[bool, str]] = mqtt_probe,
) -> CheckResult:
    ok, detail = probe(host, port, timeout=timeout, username=username, password=password)
    return CheckResult(
        "MQTT Broker",
        "pass" if ok else "fail",
        detail,
        "" if ok else "启动 Mosquitto（docker compose 或本机服务），检查端口/账号配置",
        "service",
    )


def check_rtsp_service(
    host: str, port: int, *, timeout: float = 3.0, probe: Callable[..., tuple[bool, str]] = rtsp_probe
) -> CheckResult:
    ok, detail = probe(host, port, timeout=timeout)
    return CheckResult(
        "RTSP 服务",
        "pass" if ok else "fail",
        detail,
        "" if ok else "启动 MediaMTX 并确认 RTSP 端口/推流",
        "service",
    )


def check_http_health(url: str, *, timeout: float = 3.0, name: str = "Backend Health API") -> CheckResult:
    try:
        status, body, _ = http_get(url, timeout=timeout)
    except OSError as exc:
        return CheckResult(name, "fail", f"请求失败 {url}: {exc}", "启动 Backend 并检查端口/防火墙", "service")
    if status != 200:
        return CheckResult(
            name, "fail", f"HTTP {status}: {redact_text(body[:160])}", "检查 Backend 日志与数据库/依赖", "service"
        )
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return CheckResult(
            name, "warn", f"HTTP 200 但响应不是 JSON: {redact_text(body[:120])}", "确认 URL 指向 /health", "service"
        )
    if isinstance(payload, dict) and payload.get("status") == "ok":
        return CheckResult(name, "pass", f"HTTP 200 status=ok ({url})", category="service")
    return CheckResult(
        name, "warn", f"HTTP 200 但 status 非 ok: {redact_text(body[:160])}", "检查 Backend 健康检查实现", "service"
    )


def check_frontend_service(url: str, *, timeout: float = 3.0) -> CheckResult:
    try:
        status, body, _ = http_get(url, timeout=timeout)
    except OSError as exc:
        return CheckResult(
            "Frontend 服务", "fail", f"请求失败 {url}: {exc}", "启动 Frontend（Docker nginx 或 npm dev）", "service"
        )
    ok = status == 200 and ("<html" in body.lower() or "purrwatch" in body.lower() or len(body) > 0)
    return CheckResult(
        "Frontend 服务",
        "pass" if ok else "fail",
        f"HTTP {status} ({url})" if ok else f"HTTP {status}，页面响应异常 ({url})",
        "" if ok else "检查 Frontend 容器/开发服务器与代理配置",
        "service",
    )


def check_hls_service(url: str, *, timeout: float = 3.0) -> CheckResult:
    try:
        status, body, _ = http_get(url, timeout=timeout)
    except OSError as exc:
        return CheckResult(
            "HLS 视频服务", "fail", f"请求失败 {url}: {exc}", "启动 MediaMTX 并确认已有 RTSP 推流", "service"
        )
    if status == 200 and "#EXTM3U" in body:
        return CheckResult("HLS 视频服务", "pass", f"HTTP 200 且返回 HLS 播放列表 ({url})", category="service")
    if status == 404:
        return CheckResult(
            "HLS 视频服务", "warn", f"HTTP 404，MediaMTX 无流或推流未启动 ({url})", "启动摄像头/推流后重试", "service"
        )
    return CheckResult(
        "HLS 视频服务", "fail", f"HTTP {status}，非 HLS 播放列表 ({url})", "检查 MediaMTX 与 HLS 地址", "service"
    )


def check_port_listening(host: str, port: int, name: str, *, timeout: float = 1.0) -> CheckResult:
    ok, detail = tcp_probe(host, port, timeout=timeout)
    return CheckResult(
        f"端口 {port}（{name}）",
        "pass" if ok else "warn",
        "监听中" if ok else f"未监听（{detail}）",
        "" if ok else "如服务应运行，请检查对应进程/容器与端口配置",
        "port",
    )


def _login_token(api_base: str, username: str, password: str, timeout: float) -> tuple[str | None, str]:
    try:
        request = urllib.request.Request(
            f"{api_base.rstrip('/')}/api/auth/login",
            data=json.dumps({"username": username, "password": password}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        token = body.get("access_token")
        return (str(token), "") if token else (None, "登录响应无 access_token")
    except Exception as exc:  # noqa: BLE001
        return None, f"登录失败: {redact_text(exc)}"


def check_camera_ai_heartbeat(
    ctx: DiagnosticContext,
    *,
    token: str | None = None,
) -> list[CheckResult]:
    """Query authenticated backend endpoints for camera/heartbeat/AI status; never logs credentials."""
    names = ("摄像头状态", "AI 运行状态", "摄像头心跳状态")
    api_base = ctx.api_base or ctx.backend_url or f"http://{ctx.host}:{ctx.backend_port}"
    # Use backend_url if set; strip /health suffix to obtain base.
    if api_base.endswith("/health"):
        api_base = api_base[: -len("/health")]
    auth_token = ctx.token if token is None else token
    if not auth_token and ctx.username and ctx.password:
        auth_token, reason = _login_token(api_base, ctx.username, ctx.password, ctx.timeout)
        if not auth_token:
            return [
                CheckResult(
                    "摄像头/AI/心跳状态",
                    "warn",
                    f"无法登录查询（{reason}）",
                    "提供 PURRWATCH_TOKEN 或检查账号",
                    "service",
                )
            ]
    if not auth_token:
        return [
            CheckResult(
                name,
                "na",
                "未提供 PURRWATCH_TOKEN/账号，无法查询登录态接口（不打印凭据）",
                "设置 PURRWATCH_TOKEN 后重试",
                "service",
            )
            for name in names
        ]
    headers = {"Authorization": f"Bearer {auth_token}"}
    try:
        status, body, _ = http_get(f"{api_base.rstrip('/')}/api/cameras", timeout=ctx.timeout, headers=headers)
        if status != 200:
            return [
                CheckResult(name, "fail", f"GET /api/cameras 返回 HTTP {status}", "检查 Backend 与 token", "service")
                for name in names
            ]
        cameras = json.loads(body)
        if not isinstance(cameras, list):
            cameras = cameras.get("items", []) if isinstance(cameras, dict) else []
        target = next((cam for cam in cameras if str(cam.get("id")) == ctx.camera_id), None)
        if target is None:
            return [
                CheckResult(
                    name, "fail", f"后台摄像头列表中没有 {ctx.camera_id}", "确认 camera_id 与后台配置一致", "service"
                )
                for name in names
            ]
    except Exception as exc:  # noqa: BLE001
        return [
            CheckResult(name, "fail", f"查询摄像头失败: {redact_text(exc)}", "检查 Backend 与网络", "service")
            for name in names
        ]
    now_ms = int(time.time() * 1000)
    online = str(target.get("status", "")).lower() == "online"
    last_seen = target.get("last_seen_ts_ms")
    # Distinguish camera online heartbeat from online status: stale last_seen means warning.
    if online and isinstance(last_seen, (int, float)) and now_ms - int(last_seen) <= 60_000:
        heartbeat = CheckResult(
            "摄像头心跳状态",
            "pass",
            f"心跳新鲜（last_seen 距今 {round((now_ms - int(last_seen)) / 1000, 1)}s）",
            category="service",
        )
    elif last_seen is None:
        heartbeat = CheckResult(
            "摄像头心跳状态", "warn", "未收到过心跳（last_seen_ts_ms=null）", "检查 AI/心跳进程与 token", "service"
        )
    else:
        heartbeat = CheckResult(
            "摄像头心跳状态",
            "warn" if now_ms - int(last_seen) <= 300_000 else "fail",
            f"最近心跳距今 {round((now_ms - int(last_seen)) / 1000, 1)}s（status={target.get('status')}）",
            "检查心跳脚本/launcher 与 Backend 连接",
            "service",
        )
    camera = CheckResult(
        "摄像头状态",
        "pass" if online else "fail",
        f"后台状态: {target.get('status')}；last_seen_ts_ms={last_seen}",
        "" if online else "检查摄像头推流、心跳与后端连接",
        "service",
    )
    try:
        status, body, _ = http_get(
            f"{api_base.rstrip('/')}/api/cameras/{urllib.parse.quote(ctx.camera_id, safe='')}/tracking",
            timeout=ctx.timeout,
            headers=headers,
        )
        if status != 200:
            ai_result = CheckResult(
                "AI 运行状态", "fail", f"GET tracking 返回 HTTP {status}", "检查 AI MQTT 发布与 Backend 订阅", "service"
            )
        else:
            payload = json.loads(body)
            stale = bool(payload.get("stale"))
            ts_ms = payload.get("ts_ms")
            age = None if not isinstance(ts_ms, (int, float)) else now_ms - int(ts_ms)
            fresh = not stale and age is not None and age <= 10_000
            ai_result = CheckResult(
                "AI 运行状态",
                "pass" if fresh else "warn",
                f"stale={stale}, ts_ms 距今={None if age is None else round(age / 1000, 1)}s, detections={len(payload.get('detections') or [])}",
                "" if fresh else "检查 AI 进程、MQTT 连接与 RTSP 输入",
                "service",
            )
    except Exception as exc:  # noqa: BLE001
        ai_result = CheckResult(
            "AI 运行状态", "warn", f"查询 tracking 失败: {redact_text(exc)}", "检查 Backend/追踪接口", "service"
        )
    return [camera, ai_result, heartbeat]


def check_lcd(device: str = "/dev/fb0") -> list[CheckResult]:
    if os.name == "nt" or not Path("/proc/fb").exists():
        return [
            CheckResult("LCD 状态", "na", "当前平台无 /proc/fb（LCD 为树莓派可选功能）", category="lcd"),
        ]
    results: list[CheckResult] = []
    try:
        proc_fb = Path("/proc/fb").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        proc_fb = ""
    results.append(
        CheckResult("LCD framebuffer 列表", "pass" if proc_fb else "warn", proc_fb or "/proc/fb 为空", category="lcd")
    )
    path = Path(device)
    if not path.exists():
        results.append(
            CheckResult("LCD 设备", "warn", f"未找到 {device}（可选功能，无屏模式可正常部署）", category="lcd")
        )
        return results
    name = path.name
    base = Path("/sys/class/graphics") / name
    virtual_size = ""
    bpp = ""
    try:
        virtual_size = (base / "virtual_size").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    try:
        bpp = (base / "bits_per_pixel").read_text(encoding="utf-8").strip()
    except OSError:
        pass
    if virtual_size == "480,320" and bpp == "16":
        results.append(CheckResult("LCD 设备", "pass", f"{device} 存在，480x320 RGB565 (bpp=16)", category="lcd"))
    elif virtual_size or bpp:
        results.append(
            CheckResult(
                "LCD 设备",
                "warn",
                f"{device} 存在，但尺寸/色深为 {virtual_size or '?'} / bpp={bpp or '?'}（期望 480,320 / 16）",
                category="lcd",
            )
        )
    else:
        results.append(CheckResult("LCD 设备", "pass", f"{device} 存在（未读到 sysfs 尺寸信息）", category="lcd"))
    return results


def check_pi_system_health() -> list[CheckResult]:
    if os.name == "nt":
        return [
            CheckResult("树莓派温度/内存/供电降频", "na", "Windows 平台不适用", category="pi"),
        ]
    results: list[CheckResult] = []
    temp_path = Path("/sys/class/thermal/thermal_zone0/temp")
    if temp_path.exists():
        try:
            temp_c = int(temp_path.read_text().strip()) / 1000.0
            status = "pass" if temp_c < 75 else ("warn" if temp_c < 85 else "fail")
            results.append(
                CheckResult(
                    "树莓派温度",
                    status,
                    f"CPU 温度 {temp_c:.1f}°C",
                    "" if status == "pass" else "检查散热/负载，避免降频",
                    "pi",
                )
            )
        except (OSError, ValueError):
            results.append(CheckResult("树莓派温度", "warn", "无法读取温度", category="pi"))
    else:
        results.append(CheckResult("树莓派温度", "na", "未找到 thermal_zone0（非树莓派或未启用）", category="pi"))
    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        try:
            values: dict[str, int] = {}
            for line in meminfo.read_text(encoding="utf-8").splitlines():
                if ":" not in line:
                    continue
                key, rest = line.split(":", 1)
                parts = rest.split()
                if parts:
                    values[key] = int(parts[0])
            total_kb = values.get("MemTotal", 0)
            available_kb = values.get("MemAvailable", 0)
            if total_kb > 0:
                ratio = available_kb / total_kb
                status = "pass" if ratio >= 0.15 else ("warn" if ratio >= 0.08 else "fail")
                results.append(
                    CheckResult(
                        "树莓派内存",
                        status,
                        f"可用 {available_kb // 1024} MB / 总计 {total_kb // 1024} MB（{ratio * 100:.1f}%）",
                        "" if status == "pass" else "释放内存或检查泄漏/僵尸进程",
                        "pi",
                    )
                )
        except (OSError, ValueError):
            results.append(CheckResult("树莓派内存", "warn", "无法读取 /proc/meminfo", category="pi"))
    vcgencmd = shutil.which("vcgencmd")
    if vcgencmd:
        try:
            result = subprocess.run([vcgencmd, "get_throttled"], capture_output=True, text=True, timeout=5, check=False)
            text = result.stdout.strip()
            value = int(text.split("=", 1)[1], 16) if "=" in text else 0
            if value == 0:
                results.append(CheckResult("树莓派供电降频", "pass", "get_throttled=0x0", category="pi"))
            else:
                current = value & 0xF
                past = (value >> 16) & 0xF
                status = "fail" if current else "warn"
                results.append(
                    CheckResult(
                        "树莓派供电降频",
                        status,
                        f"get_throttled=0x{value:x} (current_flags=0x{current:x}, past_flags=0x{past:x})",
                        "检查电源适配器/供电与散热",
                        "pi",
                    )
                )
        except Exception as exc:  # noqa: BLE001
            results.append(CheckResult("树莓派供电降频", "warn", f"vcgencmd 读取失败: {exc}", category="pi"))
    else:
        results.append(CheckResult("树莓派供电降频", "na", "未找到 vcgencmd", category="pi"))
    return results


def check_systemd_service(service_name: str = "purrwatch-portable.service", *, user: bool = True) -> CheckResult:
    if os.name == "nt" or not shutil.which("systemctl"):
        return CheckResult("systemd 服务状态", "na", "当前平台无 systemctl", category="service")
    cmd = ["systemctl", "--user" if user else "--system", "is-active", service_name]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False)
        state = (result.stdout or "").strip() or "unknown"
        if state == "active":
            return CheckResult("systemd 服务状态", "pass", f"{service_name}: active", category="service")
        enabled_cmd = ["systemctl", "--user" if user else "--system", "is-enabled", service_name]
        enabled = subprocess.run(enabled_cmd, capture_output=True, text=True, timeout=5, check=False)
        if (enabled.stdout or "").strip() in {"disabled", "static", "masked"} or "No such file" in (
            result.stderr or ""
        ):
            return CheckResult(
                "systemd 服务状态", "na", f"{service_name}: 未安装/未启用（{state}）", category="service"
            )
        return CheckResult(
            "systemd 服务状态", "fail", f"{service_name}: {state}", "检查 systemctl --user status 与日志", "service"
        )
    except Exception as exc:  # noqa: BLE001
        return CheckResult("systemd 服务状态", "warn", f"systemctl 调用失败: {exc}", category="service")


def check_process(needle: str, name: str) -> CheckResult:
    """Check local processes by cmdline substring (read-only, never kills)."""
    if os.name == "nt":
        return CheckResult(name, "na", "Windows 平台请通过 Docker/任务管理器或服务端口检查", category="process")
    proc = Path("/proc")
    if not proc.exists():
        return CheckResult(name, "na", "当前平台无 /proc", category="process")
    found: list[int] = []
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", errors="replace")
        except OSError:
            continue
        if needle in cmdline:
            found.append(int(entry.name))
    return CheckResult(
        name,
        "pass" if found else "warn",
        f"匹配进程 PID: {found}" if found else f"未发现匹配进程（{needle}）",
        "" if found else "检查服务是否启动",
        "process",
    )


def run_platform_diagnostics(ctx: DiagnosticContext) -> list[CheckResult]:
    platform_name = ctx.resolved_platform()
    root = Path(ctx.root)
    results: list[CheckResult] = []
    results.extend(check_python_environment(platform_name, require_ai=ctx.require_ai))
    if platform_name == "windows":
        results.extend(
            check_recording_dependencies(
                root,
                require_recording=ctx.require_recording,
                python_executable=ctx.recording_python,
            )
        )
    else:
        results.append(
            CheckResult(
                "录像依赖检查",
                "na",
                "录像脚本在 Windows 侧运行；树莓派侧不检查 Windows 录像依赖",
                category="recording",
            )
        )
    results.extend(
        check_models_diagnostics(
            root,
            platform_name,
            env=_default_env(),
            require_ai=ctx.require_ai,
        )
    )
    results.extend(check_config_yaml(ctx.config_path, root=root))
    results.extend(check_local_json(ctx.local_json_path))
    host = ctx.host or "127.0.0.1"
    mqtt_host = ctx.mqtt_host or host
    if platform_name == "windows":
        backend_url = ctx.backend_url or f"http://{host}:{ctx.backend_port}/health"
        frontend_url = ctx.frontend_url or f"http://{host}:{ctx.frontend_port}/"
        rtsp_host = ctx.rtsp_host or host
        hls_url = ctx.hls_url or f"http://{host}:{ctx.hls_port}/{ctx.camera_id}/index.m3u8"
        if ctx.api_base:
            api_base = ctx.api_base
        elif ctx.backend_url:
            api_base = ctx.backend_url.replace("/health", "")
        else:
            api_base = f"http://{host}:{ctx.backend_port}"
        for port, name in (
            (ctx.mqtt_port, "MQTT"),
            (ctx.backend_port, "Backend"),
            (ctx.frontend_port, "Frontend"),
            (ctx.rtsp_port, "RTSP"),
            (ctx.hls_port, "HLS"),
        ):
            results.append(check_port_listening(host, port, name))
        results.extend(check_network(host, ctx.mqtt_port))
        results.append(
            check_mqtt_service(
                mqtt_host, ctx.mqtt_port, username=ctx.mqtt_username, password=ctx.mqtt_password, timeout=ctx.timeout
            )
        )
        results.append(check_rtsp_service(rtsp_host, ctx.rtsp_port, timeout=ctx.timeout))
        results.append(check_hls_service(hls_url, timeout=ctx.timeout))
        results.append(check_http_health(backend_url, timeout=ctx.timeout))
        results.append(check_frontend_service(frontend_url, timeout=ctx.timeout))
        query_ctx = DiagnosticContext(**{**ctx.__dict__, "api_base": api_base})
        results.extend(check_camera_ai_heartbeat(query_ctx))
    else:
        rtsp_host = ctx.rtsp_host or "127.0.0.1"
        results.extend(check_pi_system_health())
        results.extend(check_lcd(ctx.framebuffer_device))
        results.append(check_systemd_service(ctx.service_name, user=True))
        results.append(check_process("pi_launcher.py run", "AI/launcher 进程"))
        results.append(check_process("rpicam-vid", "摄像头采集/推流进程（rpicam-vid）"))
        results.append(
            check_mqtt_service(
                ctx.mqtt_host or "127.0.0.1",
                ctx.mqtt_port,
                username=ctx.mqtt_username,
                password=ctx.mqtt_password,
                timeout=ctx.timeout,
            )
        )
        results.append(check_rtsp_service(rtsp_host, ctx.rtsp_port, timeout=ctx.timeout))
        results.extend(check_network(ctx.host or "127.0.0.1", ctx.mqtt_port))
        backend_url = ctx.backend_url or ctx.api_base
        if backend_url:
            if not backend_url.endswith("/health"):
                backend_url = backend_url.rstrip("/") + "/health"
            results.append(check_http_health(backend_url, timeout=ctx.timeout))
            query_ctx = DiagnosticContext(
                **{**ctx.__dict__, "api_base": ctx.api_base or backend_url.replace("/health", "")}
            )
            results.extend(check_camera_ai_heartbeat(query_ctx))
        else:
            results.append(
                CheckResult(
                    "Backend Health API",
                    "na",
                    "树莓派侧未配置 Windows Backend 地址（--api-base/--backend-url）",
                    category="service",
                )
            )
            results.append(
                CheckResult(
                    "摄像头/AI/心跳状态(后端查询)", "na", "需配置 --api-base 与 PURRWATCH_TOKEN", category="service"
                )
            )
    return results


def summarize_results(results: list[CheckResult]) -> dict[str, Any]:
    counts = {status: 0 for status in ("pass", "warn", "fail", "na")}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    return {
        "total": len(results),
        "statuses": counts,
        "passed": counts["pass"],
        "warnings": counts["warn"],
        "failures": counts["fail"],
        "not_applicable": counts["na"],
        "results": [result.as_dict() for result in results],
    }


def format_diagnostics_text(results: list[CheckResult]) -> str:
    lines = []
    for result in results:
        label = STATUS_LABELS.get(result.status, result.status)
        lines.append(f"[{label}] {result.name}: {redact_text(result.detail)}")
        if result.fix and result.status in {"warn", "fail"}:
            lines.append(f"        处理建议: {redact_text(result.fix)}")
    summary = summarize_results(results)
    lines.append(
        f"汇总: 通过 {summary['passed']} / 警告 {summary['warnings']} / 失败 {summary['failures']} / 不适用 {summary['not_applicable']}"
    )
    return "\n".join(lines)
