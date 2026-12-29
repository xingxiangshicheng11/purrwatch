"""Project root discovery, config precedence and secret redaction."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Mapping

ROOT_MARKERS = (
    Path("deploy") / "docker-compose.yml",
    Path("backend") / "requirements.txt",
    Path("ai-service") / "app" / "config.py",
)
PRECEDENCE = ("cli", "process_env", "local_json", "dotenv", "defaults")

_URL_CREDENTIAL_RE = re.compile(r"(?P<scheme>[a-zA-Z][a-zA-Z0-9+.-]*)://[^/@\s]+@")
_SECRET_KEY_HINTS = ("pass", "password", "pwd", "token", "secret", "authorization", "api_key", "apikey", "credential")


def find_project_root(start: str | Path | None = None, *, env: Mapping[str, str] | None = None) -> Path:
    """Locate repo root: PURRWATCH_ROOT > upward search for repo markers > script location."""
    env = os.environ if env is None else env
    override = str(env.get("PURRWATCH_ROOT") or "").strip()
    if override:
        candidate = Path(override).expanduser().resolve()
        if candidate.is_dir():
            return candidate
    starts: list[Path] = []
    if start is not None:
        starts.append(Path(start).expanduser().resolve())
    starts.append(Path.cwd().resolve())
    starts.append(Path(__file__).resolve())
    for origin in starts:
        base = origin if origin.is_dir() else origin.parent
        for candidate in (base, *base.parents):
            if all((candidate / marker).exists() for marker in ROOT_MARKERS):
                return candidate
    return Path(__file__).resolve().parents[2]


def parse_dotenv_text(text: str) -> dict[str, str]:
    """Parse simple KEY=VALUE .env content without executing or leaking values."""
    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            continue
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def load_dotenv(path: str | Path | None = None, *, root: Path | None = None) -> dict[str, str]:
    """Load repo-root .env if it exists; missing file returns empty mapping."""
    if path is None:
        base = root if root is not None else find_project_root()
        path = base / ".env"
    target = Path(path)
    if not target.is_file():
        return {}
    try:
        return parse_dotenv_text(target.read_text(encoding="utf-8"))
    except OSError:
        return {}


def resolve_value(
    key: str,
    *,
    cli: Mapping[str, Any] | None = None,
    env: Mapping[str, str] | None = None,
    local_json: Mapping[str, Any] | None = None,
    dotenv: Mapping[str, str] | None = None,
    default: Any = None,
) -> tuple[Any, str]:
    """Resolve one value and report its source: cli > process env > local_json > dotenv > default."""
    if cli is not None and cli.get(key) is not None and cli.get(key) != "":
        return cli[key], "cli"
    env = os.environ if env is None else env
    if key in env and str(env[key]).strip() != "":
        return env[key], "process_env"
    if local_json is not None and key in local_json and local_json[key] is not None and local_json[key] != "":
        return local_json[key], "local_json"
    if dotenv is not None and key in dotenv and str(dotenv[key]).strip() != "":
        return dotenv[key], "dotenv"
    return default, "defaults"


def get_nested(data: Any, path: str | tuple[str, ...], default: Any = None) -> Any:
    """Read a nested dict key path without assuming exact external JSON schema."""
    parts = path if isinstance(path, tuple) else tuple(path.split("."))
    current = data
    for part in parts:
        if not isinstance(current, Mapping) or part not in current:
            return default
        current = current[part]
    return current


def coerce_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def redact_text(text: Any) -> str:
    """Hide URL credentials and token/password fragments before printing/logging."""
    value = str(text)
    value = _URL_CREDENTIAL_RE.sub(lambda m: f"{m.group('scheme')}://***@", value)
    value = re.sub(
        r"(?i)(password|passwd|pwd|token|secret|authorization|api[_-]?key)\s*[:=]\s*([^\s,;]+)",
        r"\1=***",
        value,
    )
    value = re.sub(r"(?i)(Bearer)\s+[A-Za-z0-9._\-]+", r"\1 ***", value)
    return value


def redact_mapping(value: Any, *, key: str = "") -> Any:
    if isinstance(value, Mapping):
        return {str(k): redact_mapping(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_mapping(v, key=key) for v in value]
    lower = key.lower()
    if any(hint in lower for hint in _SECRET_KEY_HINTS) and value not in (None, ""):
        return "***"
    if isinstance(value, str):
        return redact_text(value)
    return value


def print_config_precedence() -> list[str]:
    return list(PRECEDENCE)
