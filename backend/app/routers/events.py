from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Event
from ..schemas import EventOut

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("", response_model=list[EventOut])
def list_events(
    camera_id: Optional[str] = None,
    category: Optional[str] = None,
    event_type: Optional[str] = None,
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
):
    query = db.query(Event)
    if camera_id:
        query = query.filter(Event.camera_id == camera_id)
    if category:
        query = query.filter(Event.category == category)
    if event_type:
        query = query.filter(Event.event_type == event_type)
    return query.order_by(Event.start_ts_ms.desc()).limit(limit).all()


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
    return {
        "event_id": event.id,
        "clip_path": event.clip_path,
        "available": False,
        "message": "framework demo: real clip not generated yet",
    }
