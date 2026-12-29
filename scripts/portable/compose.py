"""Docker Compose parameter resolution for portable Windows deployment.

Reuses the team's deploy/docker-compose.yml; only passes env values (all default
back to the original values when unset so existing team workflows are unchanged).
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from typing import Any, Mapping

from .paths import load_dotenv


@dataclass
class ComposeSettings:
    project_name: str = "purrwatch-portable"
    container_prefix: str = "purrwatch-portable"
    host: str = "127.0.0.1"
    public_host: str = "127.0.0.1"
    mqtt_port: int = 1883
    backend_port: int = 8001  # matches existing Pi local.json api_port=8001 / P1 Windows stack
    frontend_port: int = 8080
    rtsp_port: int = 8554
    hls_port: int = 8888
    media_hls_base: str = "http://127.0.0.1:8888"
    source_override: str = ""
    sources: dict[str, str] | None = None

    def as_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["sources"] = dict(self.sources or {})
        return data

    def compose_env(self) -> dict[str, str]:
        return {
            "PURRWATCH_COMPOSE_PROJECT": self.project_name,
            "PURRWATCH_CONTAINER_PREFIX": self.container_prefix,
            "PURRWATCH_MQTT_PORT": str(self.mqtt_port),
            "PURRWATCH_BACKEND_PORT": str(self.backend_port),
            "PURRWATCH_FRONTEND_PORT": str(self.frontend_port),
            "PURRWATCH_RTSP_PORT": str(self.rtsp_port),
            "PURRWATCH_HLS_PORT": str(self.hls_port),
            "PURRWATCH_MEDIA_HLS_BASE": self.media_hls_base,
        }

    def backend_health_url(self) -> str:
        return f"http://{self.host}:{self.backend_port}/health"

    def frontend_url(self) -> str:
        return f"http://{self.host}:{self.frontend_port}/"

    def hls_url(self, camera_id: str = "cam_bowls") -> str:
        return f"http://{self.host}:{self.hls_port}/{camera_id}/index.m3u8"


def resolve_compose_settings(
    *,
    cli: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    dotenv: Mapping[str, str] | None = None,
    root=None,
) -> ComposeSettings:
    env = os.environ if env is None else env
    cli = cli or {}
    dotenv = load_dotenv(root=root) if dotenv is None else dotenv

    def get(key: str, env_name: str, default: Any) -> tuple[Any, str]:
        if cli.get(key) is not None and cli.get(key) != "":
            return cli[key], "cli"
        if str(env.get(env_name, "")).strip() != "":
            return env[env_name], "process_env"
        if str(dotenv.get(env_name, "")).strip() != "":
            return dotenv[env_name], "dotenv"
        return default, "defaults"

    host, host_src = get("host", "PURRWATCH_HOST", "127.0.0.1")
    public_host, public_src = get("public_host", "PURRWATCH_PUBLIC_HOST", str(host))
    project_name, project_src = get("project_name", "PURRWATCH_COMPOSE_PROJECT", "purrwatch-portable")
    container_prefix, prefix_src = get("container_prefix", "PURRWATCH_CONTAINER_PREFIX", "purrwatch-portable")

    def get_int(key: str, env_name: str, default: int) -> tuple[int, str]:
        raw, source = get(key, env_name, default)
        try:
            value = int(str(raw))
        except ValueError:
            return default, f"invalid:{source}"
        if value <= 0 or value > 65535:
            return default, f"invalid:{source}"
        return value, source

    mqtt_port, mqtt_src = get_int("mqtt_port", "PURRWATCH_MQTT_PORT", 1883)
    backend_port, backend_src = get_int("backend_port", "PURRWATCH_BACKEND_PORT", 8001)
    frontend_port, frontend_src = get_int("frontend_port", "PURRWATCH_FRONTEND_PORT", 8080)
    rtsp_port, rtsp_src = get_int("rtsp_port", "PURRWATCH_RTSP_PORT", 8554)
    hls_port, hls_src = get_int("hls_port", "PURRWATCH_HLS_PORT", 8888)
    media_base, media_src = get("media_hls_base", "PURRWATCH_MEDIA_HLS_BASE", f"http://{host}:{hls_port}")
    source_override, _ = get("source_override", "PURRWATCH_MEDIA_SOURCE", "")
    return ComposeSettings(
        project_name=str(project_name),
        container_prefix=str(container_prefix),
        host=str(host),
        public_host=str(public_host),
        mqtt_port=mqtt_port,
        backend_port=backend_port,
        frontend_port=frontend_port,
        rtsp_port=rtsp_port,
        hls_port=hls_port,
        media_hls_base=str(media_base).rstrip("/"),
        source_override=str(source_override or ""),
        sources={
            "host": host_src,
            "public_host": public_src,
            "project_name": project_src,
            "container_prefix": prefix_src,
            "mqtt_port": mqtt_src,
            "backend_port": backend_src,
            "frontend_port": frontend_src,
            "rtsp_port": rtsp_src,
            "hls_port": hls_src,
            "media_hls_base": media_src,
        },
    )


def check_port_conflicts(settings: ComposeSettings, *, probe=None) -> list[dict[str, Any]]:
    """Return occupied configured ports (read-only; never kills processes)."""
    from .diagnostics import tcp_probe

    probe = probe or tcp_probe
    conflicts: list[dict[str, Any]] = []
    for name, port in (
        ("MQTT", settings.mqtt_port),
        ("Backend", settings.backend_port),
        ("Frontend", settings.frontend_port),
        ("RTSP", settings.rtsp_port),
        ("HLS", settings.hls_port),
    ):
        ok, detail = probe(settings.host, port, timeout=0.5)
        if ok:
            conflicts.append({"service": name, "port": port, "detail": detail})
    return conflicts
