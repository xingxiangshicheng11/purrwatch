from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..config import BASE_DIR, settings
from ..models import Camera, Recording
from .settings_manager import get_settings

MS_PER_DAY = 24 * 3600 * 1000


def recording_dir(camera_id: str, ts_ms: int) -> Path:
    day = datetime.fromtimestamp(ts_ms / 1000).strftime("%Y-%m-%d")
    return settings.storage_dir / "recordings" / camera_id / day


def clip_path_for_event(event_id: str) -> Path:
    return settings.storage_dir / "clips" / f"{event_id}.mp4"


def snapshot_path_for_event(camera_id: str, event_id: str) -> Path:
    return settings.storage_dir / "snapshots" / camera_id / f"{event_id}.jpg"


def _is_within_root(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True


def resolve_storage_path(stored_path: str | Path | None) -> Path | None:
    if not stored_path:
        return None
    raw = Path(stored_path)
    root = settings.storage_dir.resolve()
    candidates: list[Path] = []
    if raw.is_absolute():
        candidates.append(raw)
    else:
        parts = raw.parts
        if parts and parts[0] == "storage":
            candidates.append(settings.storage_dir.joinpath(*parts[1:]))
        candidates.append(BASE_DIR / raw)
        candidates.append(settings.storage_dir / raw)
    for candidate in candidates:
        resolved = candidate.resolve()
        if resolved == root or not _is_within_root(resolved, root):
            continue
        return resolved
    return None


def _is_in_allowed_subdirs(path: Path, allowed_subdirs: tuple[str, ...]) -> bool:
    root = settings.storage_dir.resolve()
    if not _is_within_root(path, root):
        return False
    relative = path.relative_to(root)
    return bool(relative.parts) and relative.parts[0] in allowed_subdirs


def resolve_storage_path_in_subdir(
    stored_path: str | Path | None,
    allowed_subdirs: tuple[str, ...],
) -> Path | None:
    path = resolve_storage_path(stored_path)
    if path is None or not _is_in_allowed_subdirs(path, allowed_subdirs):
        return None
    return path


def resolve_storage_file(
    stored_path: str | Path | None,
    allowed_subdirs: tuple[str, ...],
) -> Path | None:
    path = resolve_storage_path_in_subdir(stored_path, allowed_subdirs)
    return path if path is not None and path.is_file() else None


def _remove_empty_dirs(root: Path) -> None:
    if not root.exists():
        return
    directories = sorted(
        (path for path in root.rglob("*") if path.is_dir()),
        key=lambda path: len(path.parts),
        reverse=True,
    )
    for directory in directories:
        try:
            directory.rmdir()
        except OSError:
            continue


def cleanup_expired_recordings(
    now_ms: int,
    retention_days: int | None = None,
    allowed_camera_ids: set[str] | None = None,
) -> list[Path]:
    days = retention_days if retention_days is not None else settings.recording_retention_days
    cutoff = now_ms - max(1, int(days)) * MS_PER_DAY
    deleted: list[Path] = []
    recordings_root = settings.storage_dir / "recordings"
    if not recordings_root.exists():
        return deleted
    root = settings.storage_dir.resolve()
    for path in recordings_root.rglob("*.mp4"):
        try:
            resolved = path.resolve()
            if not _is_within_root(resolved, root):
                continue
            if allowed_camera_ids is not None:
                relative = resolved.relative_to(root)
                if not relative.parts or relative.parts[0] not in allowed_camera_ids:
                    continue
            if int(resolved.stat().st_mtime * 1000) < cutoff:
                resolved.unlink()
                deleted.append(resolved)
        except OSError:
            continue
    _remove_empty_dirs(recordings_root)
    return deleted


def run_recording_cleanup(
    db: Session,
    now_ms: int,
    retention_days: int | None = None,
    owner_id: int | None = None,
) -> dict[str, Any]:
    if retention_days is None:
        values = get_settings(db, user_id=owner_id)
        days = int(values.get("recording_retention_days", settings.recording_retention_days))
    else:
        days = int(retention_days)
    days = max(1, days)
    cutoff_ms = now_ms - days * MS_PER_DAY
    allowed_camera_ids: set[str] | None = None
    if owner_id is not None:
        allowed_camera_ids = {
            camera_id for (camera_id,) in db.query(Camera.id).filter(Camera.owner_id == owner_id).all()
        }
    deleted_files = cleanup_expired_recordings(now_ms, days, allowed_camera_ids=allowed_camera_ids)
    deleted_set = {path.resolve() for path in deleted_files}
    updated_records = 0

    expired_query = db.query(Recording).filter(Recording.end_ts_ms < cutoff_ms)
    if owner_id is not None:
        expired_query = expired_query.filter(Recording.owner_id == owner_id)
    expired_records = expired_query.all()
    for record in expired_records:
        path = resolve_storage_path(record.file_path)
        if path is not None and path.is_file() and _is_in_allowed_subdirs(path, ("recordings",)):
            try:
                path.unlink()
                resolved = path.resolve()
                if resolved not in deleted_set:
                    deleted_files.append(resolved)
                    deleted_set.add(resolved)
            except OSError:
                pass
        if record.status != "deleted":
            record.status = "deleted"
            updated_records += 1
    db.commit()
    _remove_empty_dirs(settings.storage_dir / "recordings")
    return {
        "retention_days": days,
        "deleted_file_count": len(deleted_files),
        "deleted_files": [str(path) for path in deleted_files],
        "updated_records": updated_records,
    }
