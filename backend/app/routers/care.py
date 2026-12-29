import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import CareItemState, User
from ..schemas import CareUpdate

router = APIRouter(prefix="/api/care", tags=["care"])


def _done_map(db: Session, owner_id: int) -> dict[str, bool]:
    rows = db.query(CareItemState).filter(CareItemState.owner_id == owner_id).all()
    return {row.item_key: bool(row.done) for row in rows}


@router.get("", response_model=dict[str, bool])
def list_care_done(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _done_map(db, current_user.id)


@router.put("/{item_key}", response_model=dict[str, bool])
def update_care_done(
    item_key: str,
    payload: CareUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    key = item_key.strip()
    if not key or len(key) > 128:
        raise HTTPException(status_code=422, detail="invalid care item key")
    now = int(time.time() * 1000)
    row = db.get(CareItemState, (current_user.id, key))
    if row is None:
        row = CareItemState(owner_id=current_user.id, item_key=key, done=payload.done, updated_ts_ms=now)
        db.add(row)
    else:
        row.done = payload.done
        row.updated_ts_ms = now
    db.commit()
    return _done_map(db, current_user.id)
