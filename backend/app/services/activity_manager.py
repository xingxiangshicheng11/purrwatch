from sqlalchemy.orm import Session

from ..models import ActivityRecord


def close_open_activity_records(db: Session) -> int:
    records = db.query(ActivityRecord).filter(ActivityRecord.leave_ts_ms.is_(None)).all()
    for record in records:
        record.leave_ts_ms = record.enter_ts_ms
        record.duration_s = 0.0
    if records:
        db.commit()
    return len(records)
