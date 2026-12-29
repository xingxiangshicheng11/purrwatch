from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import Alert, User
from ..schemas import AlertOut
from ..services.time_utils import beijing_date_bounds_ms

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertOut])
def list_alerts(
    date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Alert).filter(Alert.owner_id == current_user.id)
    if date:
        try:
            start_ms, end_ms = beijing_date_bounds_ms(date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid date") from exc
        query = query.filter(Alert.created_ts_ms >= start_ms, Alert.created_ts_ms < end_ms)
    return query.order_by(Alert.created_ts_ms.desc()).all()


@router.post("/{alert_id}/read", response_model=AlertOut)
def mark_alert_read(
    alert_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = db.get(Alert, alert_id)
    if not alert or alert.owner_id != current_user.id:
        raise HTTPException(status_code=404, detail="alert not found")
    alert.read = True
    db.commit()
    db.refresh(alert)
    return alert
