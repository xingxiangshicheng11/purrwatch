from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Recording
from ..schemas import RecordingOut
from ..services.recording_manager import resolve_storage_file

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
    db: Session = Depends(get_db),
):
    query = db.query(Recording)
    if camera_id:
        query = query.filter(Recording.camera_id == camera_id)
    if not include_deleted:
        query = query.filter(Recording.status != "deleted")
    if date:
        try:
            day = datetime.strptime(date, "%Y-%m-%d")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid date") from exc
        start_ms = int(day.timestamp() * 1000)
        end_ms = start_ms + 24 * 3600 * 1000
        query = query.filter(Recording.start_ts_ms < end_ms, Recording.end_ts_ms > start_ms)
    records = query.order_by(Recording.start_ts_ms.asc()).all()
    return [_to_recording_out(record) for record in records]


@router.get("/{recording_id}/file")
def get_recording_file(recording_id: int, db: Session = Depends(get_db)):
    record = db.get(Recording, recording_id)
    if not record or record.status == "deleted":
        raise HTTPException(status_code=404, detail="recording not found")
    path = resolve_storage_file(record.file_path, allowed_subdirs=("recordings",))
    if path is None:
        raise HTTPException(status_code=404, detail="recording file not found")
    return FileResponse(path=path, media_type="video/mp4")
