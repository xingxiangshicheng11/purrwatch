"""Prepare a runtime AI YAML for desktop PyTorch deployment without touching templates."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from .compose import resolve_compose_settings
from .models import verify_model
from .paths import load_dotenv, resolve_value


@dataclass
class DesktopAiRuntime:
    config_path: Path
    base_config: Path
    model_path: Path
    sources: dict[str, str]

    def as_dict(self) -> dict[str, Any]:
        return {
            "config_path": str(self.config_path),
            "base_config": str(self.base_config),
            "model_path": str(self.model_path),
            "sources": dict(self.sources),
        }


def prepare_desktop_ai_config(
    root: Path,
    *,
    cli: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
) -> DesktopAiRuntime:
    """Resolve config/model/connection values and write runtime YAML under storage/portable."""
    import yaml

    env = os.environ if env is None else env
    cli = cli or {}
    dotenv = load_dotenv(root=root)
    root = Path(root).resolve()

    config_raw, config_source = resolve_value(
        "PURRWATCH_AI_CONFIG",
        cli={"PURRWATCH_AI_CONFIG": cli.get("base_config")},
        env=env,
        dotenv=dotenv,
        default="ai-service/configs/p1_cam_bowls.yaml",
    )
    base_config = Path(str(config_raw)).expanduser()
    if not base_config.is_absolute():
        base_config = (root / base_config).resolve()
    if not base_config.is_file():
        raise FileNotFoundError(f"基础 AI 配置不存在: {base_config}")

    data = yaml.safe_load(base_config.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"基础 AI 配置根节点不是映射: {base_config}")

    model_override = cli.get("weights") or env.get("PURRWATCH_DESKTOP_WEIGHTS") or env.get("PURRWATCH_AI_WEIGHTS")
    model_check = verify_model(
        "desktop_yolo26n_cat_pt",
        root=root,
        env=env,
        override=model_override,
    )
    if model_check.status != "pass" or not model_check.path:
        raise FileNotFoundError(model_check.detail)
    model_path = Path(model_check.path)

    sources: dict[str, str] = {
        "base_config": config_source,
        "model_path": "env/cli" if model_override else "manifest_search",
    }
    model_section = data.setdefault("model", {})
    if not isinstance(model_section, dict):
        model_section = {}
        data["model"] = model_section
    model_section["weights"] = str(model_path)

    device, device_source = resolve_value(
        "device",
        cli=cli,
        env=env,
        dotenv={"device": dotenv.get("PURRWATCH_AI_DEVICE", "")},
        default=model_section.get("device", "cuda"),
    )
    model_section["device"] = str(device)
    sources["device"] = device_source

    source_override = cli.get("source")
    if source_override:
        data["source"] = str(source_override)
        if "://" in str(source_override):
            data["source_type"] = "rtsp"
        sources["source"] = "cli"
    elif env.get("PURRWATCH_AI_SOURCE"):
        data["source"] = env["PURRWATCH_AI_SOURCE"]
        if "://" in env["PURRWATCH_AI_SOURCE"]:
            data["source_type"] = "rtsp"
        sources["source"] = "process_env"

    compose = resolve_compose_settings(env=env, dotenv=dotenv, root=root)
    mqtt = data.setdefault("mqtt", {})
    if not isinstance(mqtt, dict):
        mqtt = {}
        data["mqtt"] = mqtt
    mqtt_host, mqtt_host_src = resolve_value(
        "PURRWATCH_MQTT_HOST",
        cli=cli,
        env=env,
        dotenv=dotenv,
        default=mqtt.get("host", compose.host),
    )
    mqtt_port, mqtt_port_src = resolve_value(
        "PURRWATCH_MQTT_PORT",
        cli=cli,
        env=env,
        dotenv=dotenv,
        default=mqtt.get("port", compose.mqtt_port),
    )
    mqtt["host"] = str(mqtt_host)
    try:
        mqtt["port"] = int(str(mqtt_port))
    except ValueError:
        mqtt["port"] = int(mqtt.get("port", compose.mqtt_port))
    sources["mqtt_host"] = mqtt_host_src
    sources["mqtt_port"] = mqtt_port_src
    for env_key, field in (
        ("PURRWATCH_MQTT_USERNAME", "username"),
        ("PURRWATCH_MQTT_PASSWORD", "password"),
    ):
        value = env.get(env_key)
        if value:
            mqtt[field] = value
            sources[f"mqtt_{field}"] = "process_env"

    out_raw = cli.get("out") or str(root / "storage" / "portable" / "windows" / "ai_config.yaml")
    out_path = Path(str(out_raw)).expanduser()
    if not out_path.is_absolute():
        out_path = (root / out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(out_path, 0o600)
        except OSError:
            pass
    return DesktopAiRuntime(config_path=out_path, base_config=base_config, model_path=model_path, sources=sources)
