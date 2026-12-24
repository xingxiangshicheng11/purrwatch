import time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import SensorReading, User
from ..schemas import TelemetryOut

router = APIRouter(prefix="/api/telemetry", tags=["telemetry"])


@router.get("/latest", response_model=TelemetryOut)
def latest_telemetry(
    node_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(SensorReading).filter(SensorReading.owner_id == current_user.id)
    if node_id:
        query = query.filter(SensorReading.node_id == node_id)
    reading = query.order_by(SensorReading.ts_ms.desc()).first()
    if not reading:
        raise HTTPException(status_code=404, detail="no telemetry readings")
    return reading


@router.get("/series", response_model=list[TelemetryOut])
def telemetry_series(
    hours: int = Query(default=24, ge=1, le=24 * 30),
    node_id: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cutoff = int(time.time() * 1000) - hours * 3600 * 1000
    query = db.query(SensorReading).filter(
        SensorReading.owner_id == current_user.id,
        SensorReading.ts_ms >= cutoff,
    )
    if node_id:
        query = query.filter(SensorReading.node_id == node_id)
    return query.order_by(SensorReading.ts_ms.asc()).all()
