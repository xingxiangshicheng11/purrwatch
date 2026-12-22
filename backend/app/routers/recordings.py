from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Recording
from ..schemas import RecordingOut

router = APIRouter(prefix="/api/recordings", tags=["recordings"])


@router.get("", response_model=list[RecordingOut])
def list_recordings(
    camera_id: Optional[str] = None,
    date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    db: Session = Depends(get_db),
):
    query = db.query(Recording)
    if camera_id:
        query = query.filter(Recording.camera_id == camera_id)
    if date:
        try:
            day = datetime.strptime(date, "%Y-%m-%d")
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid date") from exc
        start_ms = int(day.timestamp() * 1000)
        end_ms = start_ms + 24 * 3600 * 1000
        query = query.filter(Recording.start_ts_ms < end_ms, Recording.end_ts_ms > start_ms)
    return query.order_by(Recording.start_ts_ms.asc()).all()
