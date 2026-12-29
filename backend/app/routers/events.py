from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import Event, User
from ..schemas import EventOut
from ..services.cat_refs import cat_id_aliases
from ..services.recording_manager import resolve_storage_file

router = APIRouter(prefix="/api/events", tags=["events"])


def _get_owned_event(db: Session, event_id: str, user_id: int) -> Event:
    event = db.get(Event, event_id)
    if not event or event.owner_id != user_id:
        raise HTTPException(status_code=404, detail="event not found")
    return event


def _snapshot_stored_path(event: Event) -> str:
    return f"storage/snapshots/{event.camera_id}/{event.id}.jpg"


def _to_event_out(event: Event) -> EventOut:
    out = EventOut.model_validate(event)
    out.clip_available = bool(event.clip_path) and (
        resolve_storage_file(event.clip_path, allowed_subdirs=("clips",)) is not None
    )
    out.snapshot_available = (
        resolve_storage_file(_snapshot_stored_path(event), allowed_subdirs=("snapshots",)) is not None
    )
    return out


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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if from_ts_ms is not None and to_ts_ms is not None and from_ts_ms > to_ts_ms:
        raise HTTPException(status_code=422, detail="from_ts_ms must be <= to_ts_ms")
    query = db.query(Event).filter(Event.owner_id == current_user.id)
    if camera_id:
        query = query.filter(Event.camera_id == camera_id)
    if category:
        query = query.filter(Event.category == category)
    if event_type:
        query = query.filter(Event.event_type == event_type)
    if cat_id:
        query = query.filter(Event.cat_id.in_(cat_id_aliases(db, cat_id, owner_id=current_user.id)))
    if from_ts_ms is not None:
        query = query.filter(Event.end_ts_ms >= from_ts_ms)
    if to_ts_ms is not None:
        query = query.filter(Event.start_ts_ms <= to_ts_ms)
    rows = query.order_by(Event.start_ts_ms.desc(), Event.id.desc()).offset(offset).limit(limit).all()
    return [_to_event_out(event) for event in rows]


@router.get("/{event_id}", response_model=EventOut)
def get_event(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _to_event_out(_get_owned_event(db, event_id, current_user.id))


@router.get("/{event_id}/clip")
def get_event_clip(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = _get_owned_event(db, event_id, current_user.id)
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
def get_event_clip_file(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = _get_owned_event(db, event_id, current_user.id)
    if not event.clip_path:
        raise HTTPException(status_code=404, detail="clip not available for this event")
    clip_file = resolve_storage_file(event.clip_path, allowed_subdirs=("clips",))
    if clip_file is None:
        raise HTTPException(status_code=404, detail="clip file not found")
    return FileResponse(path=clip_file, media_type="video/mp4")


@router.get("/{event_id}/snapshot")
def get_event_snapshot(
    event_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = _get_owned_event(db, event_id, current_user.id)
    snapshot_file = resolve_storage_file(_snapshot_stored_path(event), allowed_subdirs=("snapshots",))
    if snapshot_file is None:
        raise HTTPException(status_code=404, detail="snapshot file not found")
    return FileResponse(path=snapshot_file, media_type="image/jpeg")
