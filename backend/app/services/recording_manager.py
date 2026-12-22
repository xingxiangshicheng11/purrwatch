from datetime import datetime
from pathlib import Path

from ..config import settings


def recording_dir(camera_id: str, ts_ms: int) -> Path:
    day = datetime.fromtimestamp(ts_ms / 1000).strftime("%Y-%m-%d")
    return settings.storage_dir / "recordings" / camera_id / day


def clip_path_for_event(event_id: str) -> Path:
    return settings.storage_dir / "clips" / f"{event_id}.mp4"


def snapshot_path_for_event(camera_id: str, event_id: str) -> Path:
    return settings.storage_dir / "snapshots" / camera_id / f"{event_id}.jpg"


def cleanup_expired_recordings(now_ms: int) -> list[Path]:
    cutoff = now_ms - settings.recording_retention_days * 24 * 3600 * 1000
    deleted: list[Path] = []
    recordings_root = settings.storage_dir / "recordings"
    if not recordings_root.exists():
        return deleted
    for path in recordings_root.rglob("*.mp4"):
        try:
            if int(path.stat().st_mtime * 1000) < cutoff:
                path.unlink()
                deleted.append(path)
        except OSError:
            continue
    return deleted
