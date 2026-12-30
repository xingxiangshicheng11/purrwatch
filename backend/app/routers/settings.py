import math
import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import Camera, ROIConfig, User
from ..schemas import ROIOut, ROIUpdate, SettingsOut, SettingsUpdate
from ..services.settings_manager import get_settings, update_settings

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _get_owned_camera(db: Session, camera_id: str, user_id: int) -> Camera:
    camera = db.get(Camera, camera_id)
    if not camera or camera.owner_id != user_id:
        raise HTTPException(status_code=404, detail="camera not found")
    return camera


@router.get("", response_model=SettingsOut)
def read_settings(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return get_settings(db, user_id=current_user.id)


@router.put("", response_model=SettingsOut)
@router.patch("", response_model=SettingsOut)
def write_settings(
    payload: SettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    updates = payload.model_dump(exclude_unset=True)
    if "pir_night_start" in updates or "pir_night_end" in updates:
        current = get_settings(db, user_id=current_user.id)
        start = updates.get("pir_night_start", current.get("pir_night_start"))
        end = updates.get("pir_night_end", current.get("pir_night_end"))
        if start == end:
            raise HTTPException(status_code=422, detail="pir_night_start and pir_night_end must differ")
    return update_settings(db, updates, int(time.time() * 1000), user_id=current_user.id)


@router.get("/roi", response_model=None)
def get_roi(
    camera_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if camera_id:
        _get_owned_camera(db, camera_id, current_user.id)
        row = db.get(ROIConfig, camera_id)
        if not row:
            return ROIOut(camera_id=camera_id, zones={}, updated_ts_ms=0)
        return ROIOut(camera_id=row.camera_id, zones=row.zones or {}, updated_ts_ms=row.updated_ts_ms)
    rows = (
        db.query(ROIConfig)
        .join(Camera, Camera.id == ROIConfig.camera_id)
        .filter(Camera.owner_id == current_user.id)
        .order_by(ROIConfig.camera_id)
        .all()
    )
    return [ROIOut(camera_id=row.camera_id, zones=row.zones or {}, updated_ts_ms=row.updated_ts_ms) for row in rows]


@router.put("/roi", response_model=ROIOut)
def write_roi(
    payload: ROIUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_owned_camera(db, payload.camera_id, current_user.id)
    for name, rect in payload.zones.items():
        if name not in {"food", "water", "forbidden"}:
            raise HTTPException(status_code=422, detail="unknown ROI zone")
        if rect == []:
            continue
        rects = (
            rect if name == "forbidden" and isinstance(rect, list) and rect and isinstance(rect[0], list) else [rect]
        )
        for item in rects:
            if (
                not isinstance(item, list)
                or len(item) != 4
                or any(type(v) not in (int, float) or not math.isfinite(v) for v in item)
            ):
                raise HTTPException(status_code=422, detail="invalid ROI rectangle")
            x, y, w, h = item
            if min(x, y) < 0 or min(w, h) <= 0 or x + w > 1 + 1e-9 or y + h > 1 + 1e-9:
                raise HTTPException(status_code=422, detail="ROI outside image")
    now = int(time.time() * 1000)
    row = db.get(ROIConfig, payload.camera_id)
    if row:
        now = max(now, row.updated_ts_ms + 1)
    if not row:
        row = ROIConfig(
            camera_id=payload.camera_id,
            owner_id=current_user.id,
            zones=payload.zones,
            updated_ts_ms=now,
        )
        db.add(row)
    else:
        row.owner_id = current_user.id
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
