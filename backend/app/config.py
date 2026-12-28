import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]


def _resolve_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else BASE_DIR / path


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Settings:
    def __init__(self) -> None:
        self.app_name = "PurrWatch"
        self.version = "0.1.0"
        self.db_path = _resolve_path(os.getenv("PURRWATCH_DB_PATH", "data/purrwatch.db"))
        self.storage_dir = _resolve_path(os.getenv("PURRWATCH_STORAGE_DIR", "storage"))
        self.mqtt_enabled = _env_bool("PURRWATCH_MQTT_ENABLED", False)
        self.mqtt_host = os.getenv("PURRWATCH_MQTT_HOST", "127.0.0.1")
        self.mqtt_port = int(os.getenv("PURRWATCH_MQTT_PORT", "1883"))
        self.mqtt_username = os.getenv("PURRWATCH_MQTT_USERNAME") or None
        self.mqtt_password = os.getenv("PURRWATCH_MQTT_PASSWORD") or None
        ai_identity_mode = os.getenv("PURRWATCH_AI_IDENTITY_MODE", "auto").strip().lower()
        self.ai_identity_mode = ai_identity_mode if ai_identity_mode in {"auto", "cat_only"} else "auto"
        origins = os.getenv(
            "PURRWATCH_CORS_ORIGINS",
            "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:5174,http://127.0.0.1:4173,http://127.0.0.1:5402,http://localhost:5402",
        )
        self.cors_origins = [origin.strip() for origin in origins.split(",") if origin.strip()]
        self.media_hls_base = os.getenv("PURRWATCH_MEDIA_HLS_BASE", "http://127.0.0.1:8888").rstrip("/")
        self.recording_retention_days = int(os.getenv("PURRWATCH_RECORDING_RETENTION_DAYS", "7"))
        self.sensor_node_id = os.getenv("PURRWATCH_SENSOR_NODE_ID", "bowls-01")
        self.auth_secret = os.getenv("PURRWATCH_SECRET_KEY", "purrwatch-dev-secret-change-me")
        self.auth_token_ttl_s = int(os.getenv("PURRWATCH_TOKEN_TTL_S", str(7 * 24 * 3600)))


settings = Settings()
