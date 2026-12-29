"""P1.1 portable deployment tests (no real hardware/Docker/Pi required)."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.portable import ai_config, compose, diagnostics, ffmpeg_progress, paths, pi_launcher, pi_worker
from scripts.portable.models import load_manifest, sha256_file, verify_model, verify_models

ROOT = Path(__file__).resolve().parents[2]


def _write_manifest(root: Path, files: dict[str, bytes], model_id: str = "desktop_yolo26n_cat_pt") -> Path:
    manifest_dir = root / "deploy" / "portable"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    file_specs = {name: {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()} for name, data in files.items()}
    first = next(iter(file_specs.items()))
    manifest = {
        "schema": 1,
        "models": {
            model_id: {
                "kind": "file",
                "candidates": [f"weights/{first[0]}"],
                "size": first[1]["size"],
                "sha256": first[1]["sha256"],
                "files": file_specs,
            }
        },
    }
    target = manifest_dir / "model_manifest.json"
    target.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return target


def test_find_project_root_detects_markers_and_env_override(tmp_path: Path) -> None:
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "requirements.txt").write_text("pytest\n", encoding="utf-8")
    (tmp_path / "ai-service" / "app").mkdir(parents=True)
    (tmp_path / "ai-service" / "app" / "config.py").write_text("", encoding="utf-8")
    nested = tmp_path / "deploy" / "portable" / "windows"
    nested.mkdir(parents=True)
    assert paths.find_project_root(nested, env={}) == tmp_path.resolve()
    assert paths.find_project_root(env={"PURRWATCH_ROOT": str(tmp_path)}) == tmp_path.resolve()
    assert paths.find_project_root() == ROOT.resolve()


def test_dotenv_parse_and_config_precedence(tmp_path: Path) -> None:
    env_text = "# comment\nA=from_dotenv\nexport B='quoted value'\nC=\"x=y\"\nINVALID LINE\n"
    parsed = paths.parse_dotenv_text(env_text)
    assert parsed == {"A": "from_dotenv", "B": "quoted value", "C": "x=y"}
    assert paths.resolve_value(
        "A",
        cli={"A": "from_cli"},
        env={"A": "from_env"},
        local_json={"A": "from_local"},
        dotenv={"A": "from_dotenv"},
        default="x",
    ) == ("from_cli", "cli")
    assert paths.resolve_value(
        "A", env={"A": "from_env"}, local_json={"A": "from_local"}, dotenv={"A": "from_dotenv"}, default="x"
    ) == ("from_env", "process_env")
    assert paths.resolve_value(
        "A", env={}, local_json={"A": "from_local"}, dotenv={"A": "from_dotenv"}, default="x"
    ) == ("from_local", "local_json")
    assert paths.resolve_value("A", env={}, local_json={}, dotenv={"A": "from_dotenv"}, default="x") == (
        "from_dotenv",
        "dotenv",
    )
    assert paths.resolve_value("A", env={}, local_json={}, dotenv={}, default="x") == ("x", "defaults")
    dotenv_file = tmp_path / ".env"
    dotenv_file.write_text("PURRWATCH_TEST=1\n", encoding="utf-8")
    assert paths.load_dotenv(dotenv_file) == {"PURRWATCH_TEST": "1"}
    assert paths.get_nested({"a": {"b": {"c": 3}}}, ("a", "b", "c")) == 3
    assert paths.get_nested({"a": 1}, "a.b", default=9) == 9


def test_redaction_hides_url_credentials_and_secrets() -> None:
    text = "rtsp://admin:secretpass@192.168.1.10:8554/cam token=abc123 password: topsecret Bearer xyz.123"
    redacted = paths.redact_text(text)
    assert "secretpass" not in redacted and "abc123" not in redacted
    assert "topsecret" not in redacted and "xyz.123" not in redacted
    assert "rtsp://***@192.168.1.10:8554/cam" in redacted
    mapping = paths.redact_mapping(
        {"mqtt": {"username": "u", "password": "p"}, "token": "t", "url": "rtsp://u:p@host/path"}
    )
    assert mapping["mqtt"]["password"] == "***"
    assert mapping["token"] == "***"
    assert "u:p@" not in mapping["url"]
    assert mapping["url"] == "rtsp://***@host/path"
    assert mapping["mqtt"]["username"] == "u"


def test_model_manifest_verification_real_fail_cases_and_success(tmp_path: Path) -> None:
    data = b"real-model-bytes"
    _write_manifest(tmp_path, {"best.pt": data})
    target = tmp_path / "weights" / "best.pt"
    target.parent.mkdir()
    target.write_bytes(data)
    assert sha256_file(target) == hashlib.sha256(data).hexdigest()
    result = verify_model("desktop_yolo26n_cat_pt", root=tmp_path)
    assert result.status == "pass" and result.path == str(target.resolve())

    target.write_bytes(b"tampered")
    mismatch = verify_model("desktop_yolo26n_cat_pt", root=tmp_path)
    assert mismatch.status == "fail" and "SHA256" in mismatch.detail
    target.unlink()
    missing = verify_model("desktop_yolo26n_cat_pt", root=tmp_path)
    assert missing.status == "fail" and "缺少模型" in missing.detail
    unknown = verify_model("nope", root=tmp_path)
    assert unknown.status == "fail"

    override_dir = tmp_path / "override"
    override_dir.mkdir()
    override = override_dir / "custom.pt"
    override.write_bytes(data)
    result_override = verify_model("desktop_yolo26n_cat_pt", root=tmp_path, override=override)
    assert result_override.status == "pass"
    results = verify_models(tmp_path, model_ids=["desktop_yolo26n_cat_pt"])
    assert len(results) == 1


def test_model_manifest_directory_kind(tmp_path: Path) -> None:
    manifest_dir = tmp_path / "deploy" / "portable"
    manifest_dir.mkdir(parents=True)
    model_dir = tmp_path / "models" / "ncnn"
    model_dir.mkdir(parents=True)
    files = {"metadata.yaml": b"imgsz: 640\n", "model.ncnn.param": b"param", "model.ncnn.bin": b"bin"}
    specs = {}
    for name, data in files.items():
        (model_dir / name).write_bytes(data)
        specs[name] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    manifest = {
        "schema": 1,
        "models": {
            "pi_yolo26n_cat_ncnn_fp16_640": {
                "kind": "directory",
                "candidates": ["models/ncnn"],
                "files": specs,
            }
        },
    }
    (manifest_dir / "model_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert verify_models(tmp_path)[0].status == "pass"
    (model_dir / "model.ncnn.bin").write_bytes(b"bad")
    bad = verify_models(tmp_path)[0]
    assert bad.status == "fail" and "SHA256" in bad.detail


def test_repo_model_manifest_files_are_real_shape() -> None:
    manifest = load_manifest(ROOT)
    desktop = manifest["models"]["desktop_yolo26n_cat_pt"]
    pi_model = manifest["models"]["pi_yolo26n_cat_ncnn_fp16_640"]
    assert len(desktop["sha256"]) == 64
    assert {"metadata.yaml", "model.ncnn.param", "model.ncnn.bin"} <= set(pi_model["files"])
    assert pi_model["expected_imgsz"] == [640, 640]


def test_diagnostics_python_config_json_and_status_labels(tmp_path: Path) -> None:
    results = diagnostics.check_python_environment("windows")
    assert all(item.status in diagnostics.STATUS_LABELS for item in results)
    pi_results = diagnostics.check_python_environment("pi")
    assert any(item.status == "na" for item in pi_results)

    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(
        "camera_id: cam_bowls\nsource: rtsp://127.0.0.1:8554/cam_bowls\nsource_type: rtsp\n"
        "model: {weights: weights/x.pt}\ninference: {infer_fps: 3}\nmqtt: {enabled: false}\n"
        "feeding: {enabled: false, zones: {}}\nidentity: {enabled: false}\n"
        "anomalies: {zone_intrusion: {enabled: false, zones: []}}\n",
        encoding="utf-8",
    )
    config_results = diagnostics.check_config_yaml(cfg, root=tmp_path)
    statuses = {item.name: item.status for item in config_results}
    assert statuses["AI 配置文件"] == "pass"
    assert statuses["行为 A 配置"] == "pass"
    assert statuses["个体身份识别"] == "pass"

    cfg.write_text(
        "camera_id: cam_bowls\nsource: x\nsource_type: rtsp\nmodel: {}\ninference: {}\n"
        "mqtt: {}\nfeeding: {enabled: true}\nidentity: {enabled: true}\n"
        "anomalies: {zone_intrusion: {enabled: true}}\n",
        encoding="utf-8",
    )
    warns = {item.name: item.status for item in diagnostics.check_config_yaml(cfg, root=tmp_path)}
    assert warns["行为 A 配置"] == "warn"
    assert warns["个体身份识别"] == "warn"
    bad = tmp_path / "bad.yaml"
    bad.write_text("camera_id: [unclosed", encoding="utf-8")
    assert diagnostics.check_config_yaml(bad, root=tmp_path)[0].status == "fail"
    assert diagnostics.check_config_yaml(tmp_path / "missing.yaml", root=tmp_path)[0].status == "fail"
    assert any(item.status == "fail" for item in diagnostics.check_config_yaml(cfg.parent / "bad.yaml", root=tmp_path))

    good_json = tmp_path / "local.json"
    good_json.write_text(json.dumps({"api_base": "http://127.0.0.1:8000", "password": "secret"}), encoding="utf-8")
    good = diagnostics.check_local_json(good_json)
    assert good[0].status == "pass" and "secret" not in good[0].detail
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{bad", encoding="utf-8")
    assert diagnostics.check_local_json(bad_json)[0].status == "fail"
    assert diagnostics.check_local_json(None)[0].status == "na"


def test_mqtt_probe_real_connect_packet_and_auth_fail() -> None:
    received: list[bytes] = []

    def server(response: bytes):
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def run():
            conn, _ = srv.accept()
            with conn:
                received.append(conn.recv(1024))
                conn.sendall(response)
            srv.close()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return port, thread

    port, thread = server(b"\x20\x02\x00\x00")
    ok, detail = diagnostics.mqtt_probe("127.0.0.1", port, timeout=2.0, username="u", password="p")
    thread.join(timeout=2)
    assert ok is True and "CONNACK" in detail
    assert received and received[0][0] == 0x10
    assert b"MQTT" in received[0] and b"u" in received[0]

    port2, thread2 = server(b"\x20\x02\x00\x04")
    ok2, detail2 = diagnostics.mqtt_probe("127.0.0.1", port2, timeout=2.0)
    thread2.join(timeout=2)
    assert ok2 is False and "rc=4" in detail2 or "bad credentials" in detail2
    bad, _ = diagnostics.mqtt_probe("127.0.0.1", 1, timeout=0.2)
    assert bad is False


def test_rtsp_probe_real_response_and_failure() -> None:
    def make_server(response: bytes):
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]

        def run():
            conn, _ = srv.accept()
            with conn:
                conn.recv(1024)
                conn.sendall(response)
            srv.close()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return port, thread

    port, thread = make_server(b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n")
    ok, detail = diagnostics.rtsp_probe("127.0.0.1", port, timeout=2.0)
    thread.join(timeout=2)
    assert ok is True and "RTSP/1.0 200" in detail
    port2, thread2 = make_server(b"HTTP/1.1 400 Bad\r\n\r\n")
    ok2, _ = diagnostics.rtsp_probe("127.0.0.1", port2, timeout=2.0)
    thread2.join(timeout=2)
    assert ok2 is False
    ok3, _ = diagnostics.rtsp_probe("127.0.0.1", 1, timeout=0.2)
    assert ok3 is False


def test_http_service_checks_and_camera_heartbeat_mocking(monkeypatch) -> None:
    def fake_http_get(url, timeout=3.0, headers=None):
        if url.endswith("/health"):
            return 200, json.dumps({"status": "ok"}), {}
        if url.endswith("/api/cameras"):
            return (
                200,
                json.dumps([{"id": "cam_bowls", "status": "online", "last_seen_ts_ms": int(time.time() * 1000)}]),
                {},
            )
        if url.endswith("/api/cameras/cam_bowls/tracking"):
            return 200, json.dumps({"stale": False, "ts_ms": int(time.time() * 1000), "detections": []}), {}
        if "index.m3u8" in url:
            return 200, "#EXTM3U\n#EXT-X-VERSION:3\n", {}
        return 200, "<html>PurrWatch</html>", {}

    monkeypatch.setattr(diagnostics, "http_get", fake_http_get)
    assert diagnostics.check_http_health("http://127.0.0.1:8000/health").status == "pass"
    assert diagnostics.check_frontend_service("http://127.0.0.1:8080/").status == "pass"
    assert diagnostics.check_hls_service("http://127.0.0.1:8888/cam_bowls/index.m3u8").status == "pass"
    ctx = diagnostics.DiagnosticContext(root=ROOT, platform="windows", token="tok-secret")
    results = diagnostics.check_camera_ai_heartbeat(ctx, token="tok-secret")
    assert [item.status for item in results] == ["pass", "pass", "pass"]
    assert "tok-secret" not in json.dumps([item.as_dict() for item in results])
    assert diagnostics.check_camera_ai_heartbeat(ctx, token="")[0].status == "na"

    def fake_404(url, timeout=3.0, headers=None):
        return 404, "no stream", {}

    monkeypatch.setattr(diagnostics, "http_get", fake_404)
    assert diagnostics.check_hls_service("http://x/index.m3u8").status == "warn"
    assert diagnostics.check_http_health("http://x/health").status == "fail"


def test_diagnostics_summary_and_windows_only_reports_na_on_pi() -> None:
    results = [
        diagnostics.CheckResult("a", "pass", "ok"),
        diagnostics.CheckResult("b", "warn", "bad password=secret"),
        diagnostics.CheckResult("c", "fail", "down"),
        diagnostics.CheckResult("d", "na", "not applicable"),
    ]
    summary = diagnostics.summarize_results(results)
    assert (summary["passed"], summary["warnings"], summary["failures"], summary["not_applicable"]) == (1, 1, 1, 1)
    text = diagnostics.format_diagnostics_text(results)
    assert "[通过]" in text and "[警告]" in text and "[失败]" in text and "[不适用]" in text
    assert "secret" not in text
    assert diagnostics.check_lcd()[0].status in {"pass", "warn", "na"}
    assert diagnostics.check_pi_system_health()[0].status in {"pass", "warn", "fail", "na"}
    assert diagnostics.check_systemd_service("x").status in {"pass", "warn", "fail", "na"}


def test_recording_dependency_diagnostics_optional_and_required(tmp_path: Path) -> None:
    base_tools = diagnostics.check_recording_tools(require_recording=False, which=lambda name: None, env={})
    required_tools = diagnostics.check_recording_tools(require_recording=True, which=lambda name: None, env={})
    assert base_tools.status == "warn" and required_tools.status == "fail"
    assert base_tools.category == "recording"
    assert "ffmpeg" in base_tools.detail and "ffprobe" in base_tools.detail
    assert "install.ps1 -WithRecording" in base_tools.fix
    assert "管理员" in base_tools.fix

    present_tools = diagnostics.check_recording_tools(
        require_recording=True, which=lambda name: f"C:/tools/{name}.exe", env={}
    )
    assert present_tools.status == "pass"
    assert "ffmpeg" in present_tools.detail and "ffprobe" in present_tools.detail

    # WinGet user-scope package fallback (mirrors media_pipeline.py) is recognized even before PATH refresh.
    local_appdata = tmp_path / "localappdata"
    pkg_bin = local_appdata / "Microsoft" / "WinGet" / "Packages" / "Gyan.FFmpeg_test" / "ffmpeg-1" / "bin"
    pkg_bin.mkdir(parents=True)
    for name in ("ffmpeg.exe", "ffprobe.exe"):
        (pkg_bin / name).write_bytes(b"stub")
    winget_tools = diagnostics.check_recording_tools(
        require_recording=True, which=lambda name: None, env={"LOCALAPPDATA": str(local_appdata)}
    )
    assert winget_tools.status == "pass"
    assert "PATH" in winget_tools.detail

    httpx_missing = diagnostics.check_recording_httpx(
        require_recording=False, module_present=lambda name: False, python_executable="C:/py/record.exe"
    )
    assert httpx_missing.status == "warn" and "C:/py/record.exe" in httpx_missing.detail
    assert "install.ps1 -WithRecording" in httpx_missing.fix
    httpx_required = diagnostics.check_recording_httpx(
        require_recording=True, module_present=lambda name: False, python_executable="C:/py/record.exe"
    )
    assert httpx_required.status == "fail"
    httpx_ok = diagnostics.check_recording_httpx(
        require_recording=True, module_present=lambda name: name == "httpx", python_executable="C:/py/record.exe"
    )
    assert httpx_ok.status == "pass"

    storage_ok = diagnostics.check_recording_storage(tmp_path, require_recording=True, env={})
    assert storage_ok.status == "pass" and "recordings" in storage_ok.detail
    assert (tmp_path / "storage" / "recordings").is_dir()
    assert list((tmp_path / "storage" / "recordings").glob(".purrwatch_write_check_*")) == []
    custom_storage = tmp_path / "custom_storage"
    env_result = diagnostics.check_recording_storage(
        tmp_path, require_recording=True, env={"PURRWATCH_STORAGE_DIR": "custom_storage"}
    )
    assert env_result.status == "pass" and str(custom_storage / "recordings") in env_result.detail
    blocked_root = tmp_path / "blocked"
    (blocked_root / "storage").mkdir(parents=True)
    (blocked_root / "storage" / "recordings").write_bytes(b"not-a-dir")
    blocked_base = diagnostics.check_recording_storage(blocked_root, require_recording=False)
    blocked_required = diagnostics.check_recording_storage(blocked_root, require_recording=True)
    assert blocked_base.status == "warn" and blocked_required.status == "fail"
    assert "storage" in blocked_required.fix

    all_results = diagnostics.check_recording_dependencies(
        tmp_path,
        require_recording=True,
        env={},
        which=lambda name: f"C:/tools/{name}.exe",
        module_present=lambda name: True,
    )
    assert len(all_results) == 3
    assert [item.category for item in all_results] == ["recording"] * 3
    assert all(item.status == "pass" for item in all_results)
    assert diagnostics.format_diagnostics_text(all_results)


def test_windows_recording_dependency_scripts_are_opt_in() -> None:
    import scripts.portable_cli as portable_cli

    install = (ROOT / "deploy" / "portable" / "windows" / "install.ps1").read_text(encoding="utf-8-sig")
    diagnose = (ROOT / "deploy" / "portable" / "windows" / "diagnose.ps1").read_text(encoding="utf-8-sig")
    start = (ROOT / "deploy" / "portable" / "windows" / "start.ps1").read_text(encoding="utf-8-sig")
    assert "[switch]$WithRecording" in install
    assert "[switch]$WithRecording" in diagnose
    assert "'--require-recording'" in diagnose
    assert all(token in install for token in ("ffmpeg", "ffprobe", "httpx"))
    assert "--scope user" in install and "--id Gyan.FFmpeg" in install
    assert "IsInRole" in install and "管理员" in install
    assert "PATH 刷新要求" in install and "重新打开" in install
    assert "scripts\\media_pipeline.py" in install
    assert "requirements.txt" in install
    assert "Resolve-PurrWatchRecordingPython" in install and "Resolve-PurrWatchRecordingPython" in diagnose
    assert "elseif (-not $WithRecording)" in install
    assert "media_pipeline" not in start and "recording" not in start.lower()

    args = SimpleNamespace(
        root=str(ROOT),
        platform="windows",
        host="127.0.0.1",
        mqtt_host="",
        mqtt_port=1883,
        backend_url="",
        frontend_url="",
        rtsp_host="",
        rtsp_port=8554,
        hls_url="",
        backend_port=8001,
        frontend_port=8080,
        hls_port=8888,
        api_base="",
        camera_id="cam_bowls",
        config=None,
        local_json=None,
        framebuffer="/dev/fb0",
        service_name="purrwatch-portable.service",
        timeout=3.0,
        require_ai=False,
        require_recording=True,
        recording_python="C:/py/record.exe",
    )
    ctx = portable_cli._build_context(args)
    assert ctx.require_recording is True
    assert ctx.recording_python == "C:/py/record.exe"
    assert ctx.backend_port == 8001

    target_missing = diagnostics.check_recording_httpx(
        require_recording=True, python_executable="C:/nonexistent/record-python.exe"
    )
    assert target_missing.status == "fail" and "scripts/requirements.txt" in target_missing.fix


def test_compose_defaults_and_precedence_preserve_team_compose(tmp_path: Path) -> None:
    defaults = compose.resolve_compose_settings(cli={}, env={}, dotenv={}, root=ROOT)
    assert defaults.compose_env() == {
        "PURRWATCH_COMPOSE_PROJECT": "purrwatch-portable",
        "PURRWATCH_CONTAINER_PREFIX": "purrwatch-portable",
        "PURRWATCH_MQTT_PORT": "1883",
        "PURRWATCH_BACKEND_PORT": "8001",
        "PURRWATCH_FRONTEND_PORT": "8080",
        "PURRWATCH_RTSP_PORT": "8554",
        "PURRWATCH_HLS_PORT": "8888",
        "PURRWATCH_MEDIA_HLS_BASE": "http://127.0.0.1:8888",
    }
    # Pi existing local.json uses host 10.205.254.104 and api_port 8001; formal Windows stack must match.
    assert defaults.backend_health_url() == "http://127.0.0.1:8001/health"
    pi_legacy = pi_launcher.resolve_pi_settings(
        _pi_root(tmp_path / "portmatch"),
        cli={"config_path": str(tmp_path / "portmatch" / "deploy" / "portable" / "pi" / "pi_cam_bowls.yaml")},
        env={},
        local_json_path=tmp_path / "missing.json",
    )
    assert pi_legacy.api_port == defaults.backend_port == 8001
    assert pi_legacy.mqtt_port == defaults.mqtt_port == 1883
    assert pi_legacy.rtsp_port == defaults.rtsp_port == 8554
    custom = compose.resolve_compose_settings(
        cli={"mqtt_port": 11883},
        env={"PURRWATCH_BACKEND_PORT": "18000", "PURRWATCH_HOST": "0.0.0.0"},
        dotenv={"PURRWATCH_FRONTEND_PORT": "18080"},
        root=ROOT,
    )
    assert custom.mqtt_port == 11883 and custom.backend_port == 18000
    assert custom.frontend_port == 18080 and custom.host == "0.0.0.0"
    assert custom.backend_health_url() == "http://0.0.0.0:18000/health"
    conflicts = compose.check_port_conflicts(custom, probe=lambda host, port, timeout=0.5: (port == 18000, "x"))
    assert [item["service"] for item in conflicts] == ["Backend"]
    compose_text = (ROOT / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    assert "${PURRWATCH_MQTT_PORT:-1883}:1883" in compose_text
    assert "${PURRWATCH_CONTAINER_PREFIX:-purrwatch}-backend" in compose_text
    assert "${PURRWATCH_BACKEND_PORT:-8000}:8000" in compose_text
    assert "${PURRWATCH_FRONTEND_PORT:-8080}:80" in compose_text
    assert "${PURRWATCH_RTSP_PORT:-8554}:8554" in compose_text
    assert "${PURRWATCH_HLS_PORT:-8888}:8888" in compose_text
    assert "PURRWATCH_MEDIA_HLS_BASE:-http://127.0.0.1:8888" in compose_text


def test_ffmpeg_progress_dual_metric_health_check() -> None:
    progress = ffmpeg_progress.Progress()
    assert progress.healthy(now=100.0, timeout_s=5.0) is False
    assert progress.update("out_time_us", "0", now=100.0) is False
    assert progress.update("out_time_us", "1000000", now=100.0) is True
    assert progress.healthy(now=104.0, timeout_s=5.0) is True
    assert progress.stalled(now=106.0, timeout_s=5.0) is True
    # frame-only progress must also count as healthy (dual metric check).
    progress2 = ffmpeg_progress.Progress()
    assert progress2.update("frame", "12", now=10.0) is True
    assert progress2.out_time_us == 0
    assert progress2.healthy(now=12.0, timeout_s=5.0) is True
    assert progress2.update("frame", "12", now=13.0) is False
    assert progress2.healthy(now=16.0, timeout_s=5.0) is False
    assert ffmpeg_progress.parse_progress_line("progress=continue") is None
    assert ffmpeg_progress.parse_progress_line("out_time_us=N/A") is None
    assert ffmpeg_progress.parse_progress_line("frame=7") == ("frame", "7")

    lines = ["frame=1", "out_time_us=100", "progress=continue", "garbage", "fps=30/1", "speed=1.0x"]
    p3 = ffmpeg_progress.Progress()
    clock = iter([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
    assert p3.feed_lines(lines, now_fn=lambda: next(clock)) >= 2
    assert p3.frame == 1 and p3.out_time_us == 100 and p3.fps == 30.0 and p3.speed == "1.0x"
    assert "frame" in p3.as_dict()
    # Legacy Progress.update semantics: string line input, strictly increasing, age/8s timeout.
    legacy = ffmpeg_progress.Progress()
    assert legacy.update("out_time_us=0") is False
    assert legacy.healthy(now=100.0) is False
    assert legacy.update("out_time_us=1000000") is True
    legacy.last_update_monotonic = 100.0
    assert legacy.healthy(now=107.9, timeout_s=8.0) is True
    assert legacy.healthy(now=108.0, timeout_s=8.0) is False
    assert legacy.update("out_time_us=900000") is False  # legacy only accepts strictly increasing
    assert legacy.age(now=109.0) == 9.0


def _pi_root(tmp_path: Path, local_json: dict | None = None) -> Path:
    deploy_dir = tmp_path / "deploy" / "portable" / "pi"
    deploy_dir.mkdir(parents=True)
    template = (ROOT / "deploy" / "portable" / "pi" / "pi_cam_bowls.yaml").read_text(encoding="utf-8")
    (deploy_dir / "pi_cam_bowls.yaml").write_text(template, encoding="utf-8")
    if local_json is not None:
        (deploy_dir / "local.json").write_text(json.dumps(local_json), encoding="utf-8")
    (tmp_path / "deploy" / "portable").mkdir(parents=True, exist_ok=True)
    return tmp_path


def test_pi_settings_precedence_local_json_and_env(tmp_path: Path) -> None:
    root = _pi_root(
        tmp_path,
        local_json={
            "camera_id": "cam_local",
            "api_base": "http://10.0.0.5:8000",
            "mqtt": {"host": "10.0.0.5", "port": 1884, "username": "u", "password": "local-secret"},
            "rtsp": {"publish_url": "rtsp://10.0.0.5:8554/cam_bowls"},
            "display": {"mode": "off", "device": "/dev/fb0"},
        },
    )
    settings = pi_launcher.resolve_pi_settings(
        root,
        env={"PURRWATCH_MQTT_PORT": "2883", "PURRWATCH_API_BASE": "http://env:8000"},
        local_json_path=root / "deploy" / "portable" / "pi" / "local.json",
    )
    assert settings.camera_id == "cam_local"
    assert settings.mqtt_host == "10.0.0.5"
    assert settings.mqtt_port == 2883  # process env beats local.json
    assert settings.api_base == "http://env:8000"
    assert settings.rtsp_url == "rtsp://10.0.0.5:8554/cam_bowls"
    assert settings.display_mode == "off"
    assert settings.framebuffer_device == "/dev/fb0"
    public = settings.public_dict()
    assert public["mqtt_password"] == "***"
    assert "local-secret" not in json.dumps(public)
    assert public["sources"]["mqtt_port"] == "process_env"
    # CLI beats env
    cli_settings = pi_launcher.resolve_pi_settings(
        root,
        cli={"mqtt_port": 3883, "display_mode": "on"},
        env={"PURRWATCH_MQTT_PORT": "2883"},
        local_json_path=root / "deploy" / "portable" / "pi" / "local.json",
    )
    assert cli_settings.mqtt_port == 3883 and cli_settings.display_mode == "on"


def test_pi_runtime_config_commands_and_conflicts(tmp_path: Path) -> None:
    root = _pi_root(tmp_path)
    settings = pi_launcher.resolve_pi_settings(
        root,
        cli={"rtsp_url": "rtsp://127.0.0.1:8554/cam_bowls", "camera_id": "cam_bowls"},
        env={},
    )
    settings.runtime_src = tmp_path / "runtime"
    settings.model_dir = tmp_path / "model"
    settings.runtime_dir = tmp_path / "runtime_dir"
    runtime = pi_launcher.build_runtime_config(settings)
    text = runtime.read_text(encoding="utf-8")
    assert "rtsp://127.0.0.1:8554/cam_bowls" in text
    assert "enabled: false" in text  # behavior A / identity defaults preserved
    assert "client_id: purrwatch-ai-cam_bowls-portable" in text or "purrwatch-ai-cam_bowls-portable" in text

    camera_cmd = pi_launcher.build_camera_command(
        settings, which=lambda name: "/usr/bin/rpicam-vid" if name == "rpicam-vid" else None
    )
    assert camera_cmd[0].endswith("rpicam-vid") and "-o" in camera_cmd and camera_cmd[-1] == "-"
    custom = pi_launcher.PiSettings(**{**settings.__dict__, "camera_command": "/opt/cam --flag"})
    assert pi_launcher.build_camera_command(custom) == ["/opt/cam", "--flag"]
    missing = pi_launcher.PiSettings(**{**settings.__dict__, "camera_command": ""})
    with pytest.raises(RuntimeError, match="rpicam-vid"):
        pi_launcher.build_camera_command(missing, which=lambda name: None)
    ffmpeg_cmd = pi_launcher.build_ffmpeg_publish_command(settings, ffmpeg_exe="ffmpeg")
    assert "-progress" in ffmpeg_cmd and "pipe:1" in ffmpeg_cmd
    assert "-rtsp_transport" in ffmpeg_cmd and "tcp" in ffmpeg_cmd
    assert ffmpeg_cmd[-1] == settings.rtsp_url
    custom_ff = pi_launcher.PiSettings(
        **{**settings.__dict__, "ffmpeg_command": "ffmpeg -i - -progress pipe:1 {rtsp_url}"}
    )
    assert pi_launcher.build_ffmpeg_publish_command(custom_ff)[-1] == settings.rtsp_url
    worker_cmd = pi_launcher.build_worker_command(settings, runtime)
    assert "--display" in worker_cmd and "--framebuffer" in worker_cmd and "--threads" in worker_cmd
    assert worker_cmd[worker_cmd.index("--model-dir") + 1] == str(settings.model_dir)

    # detect_conflicts reads /proc and systemctl (read-only, no killing)
    proc_root = tmp_path / "proc"
    (proc_root / "123").mkdir(parents=True)
    (proc_root / "123" / "cmdline").write_bytes(b"python\x00/home/jizhi/purrwatch-launcher/purrwatch_service.py\x00")
    conflicts = pi_launcher.detect_conflicts(proc_root=proc_root, which=lambda name: None)
    assert len(conflicts) == 1
    assert pi_launcher.is_our_launcher_process(123, proc_root=proc_root) is False
    (proc_root / "456").mkdir()
    (proc_root / "456" / "cmdline").write_bytes(b"python\x00scripts/portable/pi_launcher.py\x00run\x00")
    assert pi_launcher.is_our_launcher_process(456, proc_root=proc_root) is True
    # Old launcher started with bare filename from its cwd must also be detected.
    (proc_root / "789").mkdir()
    (proc_root / "789" / "cmdline").write_bytes(b"python\x00purrwatch_service.py\x00")
    conflicts2 = pi_launcher.detect_conflicts(proc_root=proc_root, which=lambda name: None)
    assert any("789" in item for item in conflicts2)
    # Portable worker must not be treated as the old service.
    (proc_root / "790").mkdir()
    (proc_root / "790" / "cmdline").write_bytes(b"python\x00scripts/portable/pi_worker.py\x00--config\x00x\x00")
    conflicts3 = pi_launcher.detect_conflicts(proc_root=proc_root, which=lambda name: None)
    assert not any("790" in item for item in conflicts3)
    (proc_root / "791").mkdir()
    (proc_root / "791" / "cmdline").write_bytes(b"rpicam-vid\x00-t\x000\x00-o\x00-\x00")
    conflicts4 = pi_launcher.detect_conflicts(proc_root=proc_root, which=lambda name: None)
    assert any("791" in item and "摄像头采集进程" in item for item in conflicts4)
    empty_proc = tmp_path / "empty_proc"
    empty_proc.mkdir()
    assert pi_launcher.detect_conflicts(proc_root=empty_proc, which=lambda name: None) == []


def test_model_manifest_search_dirs_bounded(tmp_path: Path) -> None:
    manifest_dir = tmp_path / "deploy" / "portable"
    manifest_dir.mkdir(parents=True)
    target = tmp_path / "pi_home" / "models" / "yolo26n_cat_ncnn_fp16_640"
    target.mkdir(parents=True)
    data = b"x"
    (target / "model.bin").write_bytes(data)
    manifest = {
        "schema": 1,
        "models": {
            "pi_model": {
                "kind": "directory",
                "candidates": [],
                "search_dir_name": "yolo26n_cat_ncnn_fp16_640",
                "search_dirs": [str(tmp_path / "pi_home")],
                "files": {"model.bin": {"size": 1, "sha256": hashlib.sha256(data).hexdigest()}},
            }
        },
    }
    (manifest_dir / "model_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    result = verify_model("pi_model", root=tmp_path)
    assert result.status == "pass" and Path(result.path) == target.resolve()


def test_heartbeat_worker_retries_and_never_leaks_credentials(tmp_path: Path) -> None:
    root = _pi_root(tmp_path)
    settings = pi_launcher.resolve_pi_settings(
        root,
        env={
            "PURRWATCH_API_BASE": "http://127.0.0.1:8000",
            "PURRWATCH_USERNAME": "demo",
            "PURRWATCH_PASSWORD": "pw-secret",
        },
    )
    calls: list[tuple[str, str, dict | None, str | None]] = []

    def fake_request(method, url, payload, token=None, timeout=5.0):
        calls.append((method, url, payload, token))
        if url.endswith("/api/auth/login"):
            return 200, {"access_token": "tok-new"}
        if token == "tok-new":
            return 200, {"status": "online"}
        return 401, {}

    worker = pi_launcher.HeartbeatWorker(settings, threading.Event(), request_fn=fake_request)
    assert worker.step() is True
    assert worker.sent == 1 and worker._token == "tok-new"
    assert calls[0][1].endswith("/api/auth/login")
    assert calls[1][1].endswith("/api/cameras/cam_bowls/heartbeat")
    assert calls[1][2]["online"] is True

    # Existing token with 401 clears token and falls back to login next step.
    settings2 = pi_launcher.PiSettings(**{**settings.__dict__, "password": "pw-secret"})
    state: list[dict] = []
    worker2 = pi_launcher.HeartbeatWorker(
        settings2, threading.Event(), state_callback=state.append, request_fn=fake_request
    )
    worker2._token = "expired"
    assert worker2.step() is False
    assert worker2._token == ""
    assert "pw-secret" not in json.dumps(state)
    assert worker2.step() is True

    def failing_request(method, url, payload, token=None, timeout=5.0):
        raise OSError("backend down")

    worker3 = pi_launcher.HeartbeatWorker(settings, threading.Event(), request_fn=failing_request)
    assert worker3.step() is False
    assert "backend down" in worker3.last_error


def test_pi_worker_display_modes() -> None:
    logger = SimpleNamespace(warning=lambda *args, **kwargs: None)
    assert pi_worker._resolve_display("off", "/dev/fb0", logger) is None
    assert pi_worker._resolve_display("auto", "/dev/does-not-exist-fb0", logger) is None


def test_desktop_ai_config_prepare_preserves_template_and_checks_model(tmp_path: Path) -> None:
    data = b"desktop-weight"
    _write_manifest(tmp_path, {"best.pt": data})
    model_path = tmp_path / "weights" / "best.pt"
    model_path.parent.mkdir()
    model_path.write_bytes(data)
    config_dir = tmp_path / "ai-service" / "configs"
    config_dir.mkdir(parents=True)
    base = config_dir / "p1_cam_bowls.yaml"
    original = (ROOT / "ai-service" / "configs" / "p1_cam_bowls.yaml").read_text(encoding="utf-8")
    base.write_text(original, encoding="utf-8")
    runtime = ai_config.prepare_desktop_ai_config(
        tmp_path,
        cli={"source": "rtsp://127.0.0.1:8554/cam_bowls", "device": "cpu"},
        env={},
    )
    assert runtime.config_path.is_file()
    assert runtime.model_path == model_path.resolve()
    assert base.read_text(encoding="utf-8") == original  # template untouched
    out_text = runtime.config_path.read_text(encoding="utf-8")
    assert str(model_path.resolve()) in out_text
    assert "rtsp://127.0.0.1:8554/cam_bowls" in out_text
    assert "device: cpu" in out_text
    assert "enabled: false" in out_text  # behavior A / identity disabled preserved
    config_dir.joinpath("missing.yaml").write_text(
        original.replace('weights: "weights/yolo26n_cat.pt"', 'weights: "weights/missing.pt"'), encoding="utf-8"
    )
    # No matching model candidate -> clear failure
    model_path.unlink()
    with pytest.raises(FileNotFoundError, match="缺少模型"):
        ai_config.prepare_desktop_ai_config(tmp_path, cli={}, env={})


def test_legacy_local_json_field_migration(tmp_path: Path) -> None:
    root = _pi_root(tmp_path)
    legacy_fields = {
        "host": "10.205.254.104",
        "username": "demo",
        "password": "pw-secret",
        "api_port": 8001,
        "mqtt_port": 1883,
        "rtsp_port": 8554,
        "camera_id": "cam_bowls",
        "framebuffer": "/dev/fb0",
    }
    local_path = root / "legacy_local.json"
    local_path.write_text(json.dumps(legacy_fields), encoding="utf-8")
    settings = pi_launcher.resolve_pi_settings(
        root,
        cli={"config_path": str(root / "deploy" / "portable" / "pi" / "pi_cam_bowls.yaml")},
        env={},
        local_json_path=local_path,
    )
    assert settings.host == "10.205.254.104"
    assert settings.api_port == 8001
    assert settings.rtsp_port == 8554
    assert settings.mqtt_host == "10.205.254.104"
    assert settings.mqtt_port == 1883
    assert settings.api_base == "http://10.205.254.104:8001"
    assert settings.rtsp_url == "rtsp://10.205.254.104:8554/cam_bowls"
    assert settings.framebuffer_device == "/dev/fb0"
    assert settings.camera_id == "cam_bowls"
    assert settings.username == "demo" and settings.password == "pw-secret"
    assert settings.sources["mqtt_host"] == "local_json"
    assert settings.sources["api_port"] == "local_json"
    assert settings.sources["rtsp_port"] == "local_json"
    public = settings.public_dict()
    assert public["password"] == "***" and "pw-secret" not in json.dumps(public)
    # Environment/CLI still overrides legacy local.json fields.
    override = pi_launcher.resolve_pi_settings(
        root,
        cli={"config_path": str(root / "deploy" / "portable" / "pi" / "pi_cam_bowls.yaml"), "api_port": 9001},
        env={"PURRWATCH_MQTT_PORT": "2883"},
        local_json_path=local_path,
    )
    assert override.api_base == "http://10.205.254.104:9001"
    assert override.mqtt_port == 2883


def test_pi_runtime_profiles_and_venv_python_preserved(tmp_path: Path) -> None:
    import yaml

    root = _pi_root(tmp_path)
    config_path = root / "deploy" / "portable" / "pi" / "pi_cam_bowls.yaml"
    venv_python = "/home/jizhi/purrwatch_pi_runtime/.venv/bin/python"
    settings = pi_launcher.resolve_pi_settings(
        root,
        cli={"config_path": str(config_path), "rtsp_url": "rtsp://10.0.0.5:8554/cam_bowls"},
        env={"PURRWATCH_PI_PYTHON": venv_python},
        local_json_path=root / "missing.json",
    )
    settings.runtime_dir = tmp_path / "runtime"
    settings.runtime_src = tmp_path / "runtime_src"
    settings.model_dir = tmp_path / "model"
    assert settings.python_executable == venv_python
    runtime = pi_launcher.build_runtime_config(settings)
    cfg = yaml.safe_load(runtime.read_text(encoding="utf-8"))
    assert cfg["camera_id"] == "cam_bowls"
    assert cfg["source"] == "rtsp://10.0.0.5:8554/cam_bowls"
    assert cfg["source_type"] == "rtsp" and cfg["rtsp_transport"] == "tcp"
    assert cfg["inference"]["infer_fps"] == 2.0  # legacy verified 2 FPS
    assert cfg["model"]["device"] == "cpu"
    assert cfg["identity"]["enabled"] is False
    assert cfg["mqtt"]["enabled"] is True and cfg["mqtt"]["host"] == "127.0.0.1"
    assert cfg["feeding"]["enabled"] is False
    # Default formal contract is behavior_a: close feeding/zone_intrusion events, keep pure-vision anomalies.
    assert settings.event_profile == "behavior_a"
    assert cfg["anomalies"]["zone_intrusion"]["enabled"] is False
    for kind in ("prolonged_stay", "cat_conflict", "abnormal_activity"):
        assert cfg["anomalies"][kind]["enabled"] is True
    assert cfg["output"]["jsonl_path"] is None and cfg["output"]["annotated_video"] is None
    worker_cmd = pi_launcher.build_worker_command(settings, runtime)
    assert worker_cmd[0] == venv_python  # never replace with /usr/bin/python3.13
    assert worker_cmd[worker_cmd.index("--progress-file") + 1] == str(tmp_path / "runtime" / "ai_progress.json")

    # legacy_test remains available only when explicitly selected (debug mode): all AI anomalies off.
    legacy_settings = pi_launcher.PiSettings(**{**settings.__dict__, "event_profile": "legacy_test"})
    legacy_cfg = yaml.safe_load(
        pi_launcher.build_runtime_config(legacy_settings, out_path=tmp_path / "legacy_test.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert legacy_cfg["feeding"]["enabled"] is False
    for kind in ("zone_intrusion", "prolonged_stay", "cat_conflict", "abnormal_activity"):
        assert legacy_cfg["anomalies"][kind]["enabled"] is False
    assert legacy_cfg["identity"]["enabled"] is False

    config_profile = pi_launcher.PiSettings(**{**settings.__dict__, "event_profile": "config"})
    config_cfg = yaml.safe_load(
        pi_launcher.build_runtime_config(config_profile, out_path=tmp_path / "config_profile.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert config_cfg["anomalies"]["prolonged_stay"]["enabled"] is True
    assert config_cfg["identity"]["enabled"] is False

    # camera_id mismatch must fail (legacy behavior).
    mismatch = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    mismatch["camera_id"] = "other_cam"
    mismatch_path = tmp_path / "mismatch.yaml"
    mismatch_path.write_text(yaml.safe_dump(mismatch, allow_unicode=True), encoding="utf-8")
    mismatch_settings = pi_launcher.PiSettings(**{**settings.__dict__, "config_path": mismatch_path})
    with pytest.raises(RuntimeError, match="camera_id 与现有配置不一致"):
        pi_launcher.build_runtime_config(mismatch_settings, out_path=tmp_path / "mismatch_out.yaml")


def test_camera_ffmpeg_commands_match_legacy_verified_args(tmp_path: Path) -> None:
    root = _pi_root(tmp_path)
    settings = pi_launcher.resolve_pi_settings(
        root,
        cli={
            "config_path": str(root / "deploy" / "portable" / "pi" / "pi_cam_bowls.yaml"),
            "rtsp_url": "rtsp://h:8554/cam_bowls",
        },
        env={},
        local_json_path=root / "missing.json",
    )
    camera_cmd = pi_launcher.build_camera_command(
        settings, which=lambda name: "/usr/bin/rpicam-vid" if name == "rpicam-vid" else None
    )
    assert camera_cmd == [
        "/usr/bin/rpicam-vid",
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
    ffmpeg_cmd = pi_launcher.build_ffmpeg_publish_command(settings, ffmpeg_exe="/usr/bin/ffmpeg")
    assert ffmpeg_cmd == [
        "/usr/bin/ffmpeg",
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
        "rtsp://h:8554/cam_bowls",
    ]
    settings_ffmpeg_missing = pi_launcher.PiSettings(**{**settings.__dict__, "ffmpeg_command": ""})
    original_which = pi_launcher.shutil.which
    try:
        pi_launcher.shutil.which = lambda name: None
        with pytest.raises(RuntimeError, match="缺少命令: ffmpeg"):
            pi_launcher.build_ffmpeg_publish_command(settings_ffmpeg_missing)
    finally:
        pi_launcher.shutil.which = original_which


def test_heartbeat_requires_healthy_stream_before_login_or_send(tmp_path: Path) -> None:
    root = _pi_root(tmp_path)
    settings = pi_launcher.resolve_pi_settings(
        root,
        cli={"config_path": str(root / "deploy" / "portable" / "pi" / "pi_cam_bowls.yaml")},
        env={
            "PURRWATCH_API_BASE": "http://127.0.0.1:8001",
            "PURRWATCH_USERNAME": "demo",
            "PURRWATCH_PASSWORD": "pw-secret",
            "PURRWATCH_PI_LOCAL_JSON": str(root / "missing.json"),
        },
        local_json_path=root / "missing.json",
    )
    calls: list[tuple[str, str]] = []

    def fake_request(method, url, payload, token=None, timeout=5.0):
        calls.append((method, url))
        if url.endswith("/api/auth/login"):
            return 200, {"access_token": "tok"}
        return 200, {"status": "online"}

    healthy = {"ok": False}
    worker = pi_launcher.HeartbeatWorker(
        settings, threading.Event(), request_fn=fake_request, stream_ok_fn=lambda: healthy["ok"]
    )
    assert worker.step() is False
    assert calls == []
    assert "stream unhealthy" in worker.last_error
    healthy["ok"] = True
    assert worker.step() is True
    assert calls[0][1].endswith("/api/auth/login")
    assert calls[1][1].endswith("/api/cameras/cam_bowls/heartbeat")
    assert worker.last_ok_wall is not None


def test_publisher_progress_strict_health_and_restart_rule(tmp_path: Path) -> None:
    publisher = pi_launcher.PublisherProcess(
        ["camera"], ["ffmpeg"], log_dir=tmp_path / "logs", progress_timeout_s=8.0, startup_grace_s=25.0
    )
    publisher.camera = SimpleNamespace(poll=lambda: None)
    publisher.ffmpeg = SimpleNamespace(poll=lambda: None)
    publisher.started_at = 100.0
    assert publisher.alive() is True
    assert publisher.progress_healthy(now=110.0) is False  # no progress yet
    assert publisher.should_restart(now=110.0) is False  # startup grace 25s
    assert publisher.should_restart(now=126.0) is True  # stalled >25s without progress
    assert publisher.progress.update("frame=3", now=130.0) is True
    assert publisher.progress_healthy(now=137.9) is True
    assert publisher.should_restart(now=137.9) is False
    assert publisher.progress_healthy(now=138.0) is False  # age >= 8s
    assert publisher.should_restart(now=138.0) is True
    publisher.camera = SimpleNamespace(poll=lambda: 1)
    assert publisher.should_restart(now=131.0) is True and publisher.progress_healthy(now=131.0) is False


def test_default_event_profile_is_behavior_a_regression(tmp_path: Path) -> None:
    import yaml

    root = _pi_root(tmp_path)
    config_path = root / "deploy" / "portable" / "pi" / "pi_cam_bowls.yaml"
    settings = pi_launcher.resolve_pi_settings(
        root,
        cli={"config_path": str(config_path)},
        env={},
        local_json_path=root / "missing.json",
    )
    assert settings.event_profile == "behavior_a"
    settings.runtime_dir = tmp_path / "runtime"
    settings.runtime_src = tmp_path / "runtime_src"
    settings.model_dir = tmp_path / "model"
    cfg = yaml.safe_load(
        pi_launcher.build_runtime_config(settings, out_path=tmp_path / "behavior_a_default.yaml").read_text(
            encoding="utf-8"
        )
    )
    assert cfg["identity"]["enabled"] is False
    assert cfg["feeding"]["enabled"] is False
    assert cfg["anomalies"]["zone_intrusion"]["enabled"] is False
    for kind in ("prolonged_stay", "cat_conflict", "abnormal_activity"):
        assert cfg["anomalies"][kind]["enabled"] is True  # formal config pure-vision anomalies kept
    # Explicit CLI/env selection works for debug legacy_test and stays opt-in only.
    legacy = pi_launcher.resolve_pi_settings(
        root,
        cli={"config_path": str(config_path), "event_profile": "legacy_test"},
        env={},
        local_json_path=root / "missing.json",
    )
    assert legacy.event_profile == "legacy_test"
    env_legacy = pi_launcher.resolve_pi_settings(
        root,
        cli={"config_path": str(config_path)},
        env={"PURRWATCH_PI_EVENT_PROFILE": "legacy_test"},
        local_json_path=root / "missing.json",
    )
    assert env_legacy.event_profile == "legacy_test"
    # One-click wrapper, systemd template and template YAML defaults must be consistent.
    ctl = (ROOT / "deploy" / "portable" / "pi" / "purrwatch-ctl.sh").read_text(encoding="utf-8")
    assert 'cd "$REPO_ROOT"' in ctl
    service = (ROOT / "deploy" / "portable" / "pi" / "purrwatch-portable.service.in").read_text(encoding="utf-8")
    assert "--event-profile legacy_test" not in service
    assert "behavior_a" in service
    template = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert template["feeding"]["enabled"] is False
    assert template["identity"]["enabled"] is False
    assert template["anomalies"]["zone_intrusion"]["enabled"] is False
    assert template["anomalies"]["prolonged_stay"]["enabled"] is True


def test_worker_guarantees_new_package_ai_app_origin(tmp_path: Path) -> None:
    ai_service = tmp_path / "ai-service"
    app_dir = ai_service / "app"
    app_dir.mkdir(parents=True)
    good = app_dir / "__init__.py"
    good.write_text("", encoding="utf-8")
    pi_worker._ensure_app_origin(good, ai_service)
    old_edge_app = tmp_path / "purrwatch_p1_scope_edge" / "app" / "__init__.py"
    old_edge_app.parent.mkdir(parents=True)
    old_edge_app.write_text("", encoding="utf-8")
    with pytest.raises(RuntimeError, match="不是新部署包"):
        pi_worker._ensure_app_origin(old_edge_app, ai_service)


def test_stop_process_escalates_and_private_progress_json(tmp_path: Path) -> None:
    class FakeProc:
        def __init__(self) -> None:
            self.terminated = False
            self.killed = False
            self.waits = 0

        def poll(self):
            return None if not self.killed else 0

        def terminate(self) -> None:
            self.terminated = True

        def wait(self, timeout=None):
            self.waits += 1
            if self.waits == 1:
                raise pi_launcher.subprocess.TimeoutExpired("fake", timeout)
            return 0

        def kill(self) -> None:
            self.killed = True

    proc = FakeProc()
    pi_launcher._stop_process(proc, 1.0)
    assert proc.terminated is True and proc.killed is True and proc.waits >= 2
    progress = tmp_path / "ai_progress.json"
    pi_worker._write_private_json(progress, {"pid": 123, "frames": 4, "monotonic": 5.5})
    assert json.loads(progress.read_text(encoding="utf-8")) == {"pid": 123, "frames": 4, "monotonic": 5.5}
    if os.name != "nt":
        assert progress.stat().st_mode & 0o777 == 0o600


def test_build_pi_package_excludes_secrets_and_checksum_verifies(tmp_path: Path) -> None:
    from scripts.portable import package

    result = package.build_pi_package(ROOT, name="purrwatch_p1_1_test_pkg", out_dir=tmp_path)
    archive = Path(result["archive"])
    checksum = Path(result["checksum_file"])
    assert archive.is_file() and checksum.is_file()
    files = result["files"]
    assert "scripts/portable/pi_launcher.py" in files
    assert "scripts/portable/pi_worker.py" in files
    assert "deploy/portable/pi/purrwatch-ctl.sh" in files
    assert "deploy/portable/pi/pi_cam_bowls.yaml" in files
    assert "deploy/portable/model_manifest.json" in files
    assert "ai-service/app/pi_main.py" in files
    assert "scripts/camera_heartbeat.py" in files
    for name in files:
        lower = name.lower()
        assert "local.json" not in lower or "local.example.json" in lower
        assert not lower.endswith((".log", ".pid", ".state", ".db", ".pt", ".onnx", ".bin", ".mp4"))
        assert ".env" not in lower.split("/")[-1] or lower.endswith("deploy.env.example")
    ok, message = package.verify_checksum_file(checksum, tmp_path)
    assert ok is True and "通过" in message
    archive.write_bytes(archive.read_bytes() + b"tamper")
    ok2, message2 = package.verify_checksum_file(checksum, tmp_path)
    assert ok2 is False and "不一致" in message2


def test_portable_deploy_has_no_personal_paths_and_ps_scripts_parse() -> None:
    bad_patterns = ("D:\\cat\\", "C:\\Users\\31384", "C:\\Users\\er202", "E:\\miniconda3", "E:\\English file")
    checked = [
        ROOT / "deploy" / "portable" / "windows" / "install.ps1",
        ROOT / "deploy" / "portable" / "windows" / "start.ps1",
        ROOT / "deploy" / "portable" / "windows" / "stop.ps1",
        ROOT / "deploy" / "portable" / "windows" / "start-ai.ps1",
        ROOT / "deploy" / "demo.ps1",
        ROOT / "deploy" / "net-setup.ps1",
        ROOT / "ai-service" / "configs" / "tracking.yaml",
    ]
    for path in checked:
        text = path.read_text(encoding="utf-8-sig")
        for pattern in bad_patterns:
            assert pattern not in text, f"{path} still contains {pattern}"
    import shutil
    import subprocess

    if shutil.which("powershell.exe") is None:
        pytest.skip("Windows PowerShell not available")
    ps_files = list((ROOT / "deploy" / "portable" / "windows").glob("*.ps1"))
    script = (
        "$errs=@(); "
        "Get-ChildItem -LiteralPath '"
        + str(ROOT / "deploy" / "portable" / "windows")
        + "' -Filter '*.ps1' | ForEach-Object { "
        "$t=$null; $e=$null; [void][System.Management.Automation.Language.Parser]::ParseFile($_.FullName,[ref]$t,[ref]$e); "
        "if ($e -and $e.Count -gt 0) { $errs += $_.Name } }; "
        "if ($errs.Count -gt 0) { Write-Output ($errs -join ','); exit 1 } else { Write-Output 'OK'; exit 0 }"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", script], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(ps_files) >= 7
