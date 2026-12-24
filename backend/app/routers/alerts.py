from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import Alert, User
from ..schemas import AlertOut

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertOut])
def list_alerts(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Alert).filter(Alert.owner_id == current_user.id).order_by(Alert.created_ts_ms.desc()).all()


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
