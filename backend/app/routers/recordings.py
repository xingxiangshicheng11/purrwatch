from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import Camera, Recording, User
from ..schemas import RecordingCreate, RecordingOut
from ..services.recording_manager import resolve_storage_file, resolve_storage_path_in_subdir
from ..services.time_utils import BEIJING_TZ

router = APIRouter(prefix="/api/recordings", tags=["recordings"])


def _to_recording_out(record: Recording) -> RecordingOut:
    available = record.status != "deleted" and (
        resolve_storage_file(record.file_path, allowed_subdirs=("recordings",)) is not None
    )
    return RecordingOut(
        id=record.id,
        camera_id=record.camera_id,
        file_path=record.file_path,
        start_ts_ms=record.start_ts_ms,
        end_ts_ms=record.end_ts_ms,
        size_mb=record.size_mb,
        status=record.status,
        available=available,
        play_url=f"/api/recordings/{record.id}/file" if available else None,
    )


@router.get("", response_model=list[RecordingOut])
def list_recordings(
    camera_id: Optional[str] = None,
    date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    include_deleted: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Recording).filter(Recording.owner_id == current_user.id)
    if camera_id:
        query = query.filter(Recording.camera_id == camera_id)
    if not include_deleted:
        query = query.filter(Recording.status != "deleted")
    if date:
        try:
            day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=BEIJING_TZ)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid date") from exc
        start_ms = int(day.timestamp() * 1000)
        end_ms = start_ms + 24 * 3600 * 1000
        query = query.filter(Recording.start_ts_ms < end_ms, Recording.end_ts_ms > start_ms)
    records = query.order_by(Recording.start_ts_ms.asc()).all()
    return [_to_recording_out(record) for record in records]


@router.post("", response_model=RecordingOut, status_code=201)
def register_recording(
    payload: RecordingCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.end_ts_ms <= payload.start_ts_ms:
        raise HTTPException(status_code=422, detail="end_ts_ms must be greater than start_ts_ms")
    camera = db.get(Camera, payload.camera_id)
    if not camera or camera.owner_id != current_user.id:
        raise HTTPException(status_code=404, detail="camera not found")
    resolved_path = resolve_storage_path_in_subdir(payload.file_path, allowed_subdirs=("recordings",))
    if resolved_path is None:
        raise HTTPException(status_code=422, detail="file_path must be under storage/recordings")
    size_mb = payload.size_mb
    if size_mb is None and resolved_path.is_file():
        size_mb = round(resolved_path.stat().st_size / 1024 / 1024, 2)

    record = (
        db.query(Recording)
        .filter(
            Recording.owner_id == current_user.id,
            Recording.camera_id == payload.camera_id,
            Recording.file_path == payload.file_path,
        )
        .first()
    )
    if record is None:
        record = (
            db.query(Recording)
            .filter(
                Recording.owner_id == current_user.id,
                Recording.camera_id == payload.camera_id,
                Recording.start_ts_ms == payload.start_ts_ms,
                Recording.end_ts_ms == payload.end_ts_ms,
            )
            .first()
        )
    if record is None:
        record = Recording(
            owner_id=current_user.id,
            camera_id=payload.camera_id,
            file_path=payload.file_path,
            start_ts_ms=payload.start_ts_ms,
            end_ts_ms=payload.end_ts_ms,
            size_mb=size_mb,
            status=payload.status,
        )
        db.add(record)
    else:
        record.file_path = payload.file_path
        record.start_ts_ms = payload.start_ts_ms
        record.end_ts_ms = payload.end_ts_ms
        record.size_mb = size_mb
        record.status = payload.status
    db.commit()
    db.refresh(record)
    return _to_recording_out(record)


@router.get("/{recording_id}/file")
def get_recording_file(
    recording_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    record = db.get(Recording, recording_id)
    if not record or record.owner_id != current_user.id or record.status == "deleted":
        raise HTTPException(status_code=404, detail="recording not found")
    path = resolve_storage_file(record.file_path, allowed_subdirs=("recordings",))
    if path is None:
        raise HTTPException(status_code=404, detail="recording file not found")
    return FileResponse(path=path, media_type="video/mp4")
