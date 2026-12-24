from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Event
from ..schemas import EventOut
from ..services.cat_refs import cat_id_aliases
from ..services.recording_manager import resolve_storage_file

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("", response_model=list[EventOut])
def list_events(
    camera_id: Optional[str] = None,
    category: Optional[str] = None,
    event_type: Optional[str] = None,
    cat_id: Optional[str] = None,
    from_ts_ms: Optional[int] = Query(default=None, ge=0),
    to_ts_ms: Optional[int] = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    if from_ts_ms is not None and to_ts_ms is not None and from_ts_ms > to_ts_ms:
        raise HTTPException(status_code=422, detail="from_ts_ms must be <= to_ts_ms")
    query = db.query(Event)
    if camera_id:
        query = query.filter(Event.camera_id == camera_id)
    if category:
        query = query.filter(Event.category == category)
    if event_type:
        query = query.filter(Event.event_type == event_type)
    if cat_id:
        query = query.filter(Event.cat_id.in_(cat_id_aliases(db, cat_id)))
    if from_ts_ms is not None:
        query = query.filter(Event.end_ts_ms >= from_ts_ms)
    if to_ts_ms is not None:
        query = query.filter(Event.start_ts_ms <= to_ts_ms)
    return query.order_by(Event.start_ts_ms.desc(), Event.id.desc()).offset(offset).limit(limit).all()


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: str, db: Session = Depends(get_db)):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="event not found")
    return event


@router.get("/{event_id}/clip")
def get_event_clip(event_id: str, db: Session = Depends(get_db)):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="event not found")
    if not event.clip_path:
        raise HTTPException(status_code=404, detail="clip not available for this event")
    clip_file = resolve_storage_file(event.clip_path, allowed_subdirs=("clips",))
    available = clip_file is not None
    return {
        "event_id": event.id,
        "clip_path": event.clip_path,
        "available": available,
        "clip_url": f"/api/events/{event.id}/clip/file" if available else None,
        "message": "clip ready" if available else "clip file not found",
    }


@router.get("/{event_id}/clip/file")
def get_event_clip_file(event_id: str, db: Session = Depends(get_db)):
    event = db.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=404, detail="event not found")
    if not event.clip_path:
        raise HTTPException(status_code=404, detail="clip not available for this event")
    clip_file = resolve_storage_file(event.clip_path, allowed_subdirs=("clips",))
    if clip_file is None:
        raise HTTPException(status_code=404, detail="clip file not found")
    return FileResponse(path=clip_file, media_type="video/mp4")
