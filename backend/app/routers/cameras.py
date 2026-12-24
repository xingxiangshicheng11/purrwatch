from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Camera
from ..schemas import CameraOut, CameraTrackingOut
from ..services.tracking import get_latest_tracking

router = APIRouter(prefix="/api/cameras", tags=["cameras"])


@router.get("", response_model=list[CameraOut])
def list_cameras(db: Session = Depends(get_db)):
    return db.query(Camera).order_by(Camera.id).all()


@router.get("/{camera_id}/tracking", response_model=CameraTrackingOut)
def get_camera_tracking(camera_id: str, db: Session = Depends(get_db)):
    camera = db.get(Camera, camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="camera not found")
    snapshot = get_latest_tracking(camera_id)
    if snapshot is None:
        return CameraTrackingOut(camera_id=camera_id, detections=[], stale=True)
    return CameraTrackingOut(**snapshot)
