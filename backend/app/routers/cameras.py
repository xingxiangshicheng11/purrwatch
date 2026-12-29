import time
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import Camera, User
from ..schemas import CameraCreate, CameraHeartbeat, CameraOut, CameraTrackingOut, CameraUpdate
from ..services.tracking import get_latest_tracking
from ..ws_manager import manager

router = APIRouter(prefix="/api/cameras", tags=["cameras"])


def _clean_required(value: str, field: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail=f"{field} must not be empty")
    return cleaned


def _optional_text(value: str | None) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _get_owned_camera(db: Session, camera_id: str, user_id: int) -> Camera:
    camera = db.get(Camera, camera_id)
    if not camera or camera.owner_id != user_id:
        raise HTTPException(status_code=404, detail="camera not found")
    return camera


def _generate_camera_id(db: Session) -> str:
    while True:
        candidate = f"cam-{uuid.uuid4().hex[:10]}"
        if db.get(Camera, candidate) is None:
            return candidate


@router.get("", response_model=list[CameraOut])
def list_cameras(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Camera).filter(Camera.owner_id == current_user.id).order_by(Camera.id).all()


@router.post("", response_model=CameraOut, status_code=201)
def create_camera(
    payload: CameraCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    name = _clean_required(payload.name, "name")
    existing = db.query(Camera).filter(Camera.owner_id == current_user.id).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="initial version supports only one camera per user")
    camera_id = payload.id or _generate_camera_id(db)
    if db.get(Camera, camera_id) is not None:
        raise HTTPException(status_code=409, detail="camera id already exists")
    now = int(time.time() * 1000)
    camera = Camera(
        id=camera_id,
        owner_id=current_user.id,
        name=name,
        location=_optional_text(payload.location),
        rtsp_url=_optional_text(payload.rtsp_url),
        hls_url=_optional_text(payload.hls_url),
        status="offline",
        last_seen_ts_ms=None,
        created_ts_ms=now,
    )
    db.add(camera)
    db.commit()
    db.refresh(camera)
    return camera


@router.get("/{camera_id}", response_model=CameraOut)
def get_camera(
    camera_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_owned_camera(db, camera_id, current_user.id)


@router.put("/{camera_id}", response_model=CameraOut)
@router.patch("/{camera_id}", response_model=CameraOut)
def update_camera(
    camera_id: str,
    payload: CameraUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camera = _get_owned_camera(db, camera_id, current_user.id)
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        camera.name = _clean_required(payload.name, "name")
    if "location" in fields:
        camera.location = _optional_text(payload.location)
    if "rtsp_url" in fields:
        camera.rtsp_url = _optional_text(payload.rtsp_url)
    if "hls_url" in fields:
        camera.hls_url = _optional_text(payload.hls_url)
    db.commit()
    db.refresh(camera)
    return camera


@router.delete("/{camera_id}", status_code=204)
def delete_camera(
    camera_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camera = _get_owned_camera(db, camera_id, current_user.id)
    db.delete(camera)
    db.commit()
    return None


@router.post("/{camera_id}/heartbeat", response_model=CameraOut)
def camera_heartbeat(
    camera_id: str,
    payload: CameraHeartbeat,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    camera = _get_owned_camera(db, camera_id, current_user.id)
    now = int(payload.ts_ms if payload.ts_ms is not None else time.time() * 1000)
    camera.status = "online" if payload.online else "offline"
    camera.last_seen_ts_ms = now
    db.commit()
    db.refresh(camera)
    manager.broadcast_sync(
        {
            "type": "camera_state",
            "data": {
                "camera_id": camera.id,
                "status": camera.status,
                "online": camera.status == "online",
                "last_seen_ts_ms": camera.last_seen_ts_ms,
            },
        },
        camera.owner_id,
    )
    return camera


@router.get("/{camera_id}/tracking", response_model=CameraTrackingOut)
def get_camera_tracking(
    camera_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_owned_camera(db, camera_id, current_user.id)
    snapshot = get_latest_tracking(camera_id)
    if snapshot is None:
        return CameraTrackingOut(camera_id=camera_id, detections=[], stale=True)
    return CameraTrackingOut(**snapshot)
