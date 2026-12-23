import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Camera, ROIConfig
from ..schemas import ROIOut, ROIUpdate, SettingsOut, SettingsUpdate
from ..services.settings_manager import get_settings, update_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db)):
    return get_settings(db)


@router.put("", response_model=SettingsOut)
@router.patch("", response_model=SettingsOut)
def write_settings(payload: SettingsUpdate, db: Session = Depends(get_db)):
    updates = payload.model_dump(exclude_unset=True)
    return update_settings(db, updates, int(time.time() * 1000))


@router.get("/roi", response_model=None)
def get_roi(camera_id: Optional[str] = None, db: Session = Depends(get_db)):
    if camera_id:
        camera = db.get(Camera, camera_id)
        if not camera:
            raise HTTPException(status_code=404, detail="camera not found")
        row = db.get(ROIConfig, camera_id)
        if not row:
            return ROIOut(camera_id=camera_id, zones={}, updated_ts_ms=0)
        return ROIOut(camera_id=row.camera_id, zones=row.zones or {}, updated_ts_ms=row.updated_ts_ms)
    rows = db.query(ROIConfig).order_by(ROIConfig.camera_id).all()
    return [ROIOut(camera_id=row.camera_id, zones=row.zones or {}, updated_ts_ms=row.updated_ts_ms) for row in rows]


@router.put("/roi", response_model=ROIOut)
def write_roi(payload: ROIUpdate, db: Session = Depends(get_db)):
    camera = db.get(Camera, payload.camera_id)
    if not camera:
        raise HTTPException(status_code=404, detail="camera not found")
    now = int(time.time() * 1000)
    row = db.get(ROIConfig, payload.camera_id)
    if not row:
        row = ROIConfig(camera_id=payload.camera_id, zones=payload.zones, updated_ts_ms=now)
        db.add(row)
    else:
        row.zones = payload.zones
        row.updated_ts_ms = now
    db.commit()
    db.refresh(row)
    try:
        from ..mqtt_client import publish_message

        publish_message(
            f"pet/ai/{row.camera_id}/config/roi",
            {
                "camera_id": row.camera_id,
                "ts_ms": now,
                "updated_ts_ms": row.updated_ts_ms,
                "zones": row.zones or {},
            },
        )
    except Exception:
        pass
    return ROIOut(camera_id=row.camera_id, zones=row.zones or {}, updated_ts_ms=row.updated_ts_ms)
