import time
from datetime import datetime, timedelta
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import ActivityRecord, PirActivityRecord, User
from ..schemas import ActivityBucketOut, ActivityRecordOut, ActivitySummaryOut, PirActivityRecordOut
from ..services.cat_refs import cat_id_aliases
from ..services.time_utils import beijing_datetime

router = APIRouter(prefix="/api/activity", tags=["activity"])

MS_PER_DAY = 24 * 3600 * 1000
MAX_BUCKETS = 2000


def _validate_range(from_ts_ms: Optional[int], to_ts_ms: Optional[int]) -> tuple[int, int]:
    now_ms = int(time.time() * 1000)
    resolved_to = int(to_ts_ms if to_ts_ms is not None else now_ms)
    resolved_from = int(from_ts_ms if from_ts_ms is not None else resolved_to - 7 * MS_PER_DAY)
    if resolved_from > resolved_to:
        raise HTTPException(status_code=422, detail="from_ts_ms must be <= to_ts_ms")
    return resolved_from, resolved_to


def _apply_filters(
    db: Session,
    query,
    owner_id: int,
    camera_id: Optional[str],
    cat_id: Optional[str],
    zone: Optional[str],
):
    query = query.filter(ActivityRecord.owner_id == owner_id)
    if camera_id:
        query = query.filter(ActivityRecord.camera_id == camera_id)
    if cat_id:
        query = query.filter(ActivityRecord.cat_id.in_(cat_id_aliases(db, cat_id, owner_id=owner_id)))
    if zone:
        query = query.filter(ActivityRecord.zone == zone)
    return query


def _bucket_start(dt: datetime, bucket: str) -> datetime:
    if bucket == "hour":
        return dt.replace(minute=0, second=0, microsecond=0)
    return dt.replace(hour=0, minute=0, second=0, microsecond=0)


def _bucket_end(dt: datetime, bucket: str) -> datetime:
    return dt + (timedelta(hours=1) if bucket == "hour" else timedelta(days=1))


@router.get("/records", response_model=list[ActivityRecordOut])
def list_activity_records(
    camera_id: Optional[str] = None,
    cat_id: Optional[str] = None,
    zone: Optional[str] = None,
    from_ts_ms: Optional[int] = Query(default=None, ge=0),
    to_ts_ms: Optional[int] = Query(default=None, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if from_ts_ms is not None and to_ts_ms is not None and from_ts_ms > to_ts_ms:
        raise HTTPException(status_code=422, detail="from_ts_ms must be <= to_ts_ms")
    query = _apply_filters(db, db.query(ActivityRecord), current_user.id, camera_id, cat_id, zone)
    if from_ts_ms is not None:
        query = query.filter(or_(ActivityRecord.leave_ts_ms.is_(None), ActivityRecord.leave_ts_ms >= from_ts_ms))
    if to_ts_ms is not None:
        query = query.filter(ActivityRecord.enter_ts_ms <= to_ts_ms)
    return query.order_by(ActivityRecord.enter_ts_ms.desc(), ActivityRecord.id.desc()).offset(offset).limit(limit).all()


@router.get("/pir-records", response_model=list[PirActivityRecordOut])
def list_pir_activity_records(
    node_id: Optional[str] = None,
    from_ts_ms: Optional[int] = Query(default=None, ge=0),
    to_ts_ms: Optional[int] = Query(default=None, ge=0),
    limit: int = Query(default=500, ge=1, le=2000),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if from_ts_ms is not None and to_ts_ms is not None and from_ts_ms > to_ts_ms:
        raise HTTPException(status_code=422, detail="from_ts_ms must be <= to_ts_ms")
    query = db.query(PirActivityRecord).filter(PirActivityRecord.owner_id == current_user.id)
    if node_id:
        query = query.filter(PirActivityRecord.node_id == node_id)
    if from_ts_ms is not None:
        query = query.filter(or_(PirActivityRecord.end_ts_ms.is_(None), PirActivityRecord.end_ts_ms >= from_ts_ms))
    if to_ts_ms is not None:
        query = query.filter(PirActivityRecord.start_ts_ms <= to_ts_ms)
    return query.order_by(PirActivityRecord.start_ts_ms.desc(), PirActivityRecord.id.desc()).limit(limit).all()


@router.get("/summary", response_model=ActivitySummaryOut)
def activity_summary(
    from_ts_ms: Optional[int] = Query(default=None, ge=0),
    to_ts_ms: Optional[int] = Query(default=None, ge=0),
    bucket: Literal["day", "hour"] = "day",
    camera_id: Optional[str] = None,
    cat_id: Optional[str] = None,
    zone: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_from, resolved_to = _validate_range(from_ts_ms, to_ts_ms)
    start_dt = _bucket_start(beijing_datetime(resolved_from), bucket)
    end_dt = _bucket_start(beijing_datetime(resolved_to), bucket)
    if bucket == "hour":
        bucket_count = int((end_dt - start_dt).total_seconds() // 3600) + 1
    else:
        bucket_count = (end_dt.date() - start_dt.date()).days + 1
    if bucket_count > MAX_BUCKETS:
        raise HTTPException(status_code=422, detail="requested range produces too many buckets")

    query = _apply_filters(db, db.query(ActivityRecord), current_user.id, camera_id, cat_id, zone)
    records = (
        query.filter(
            ActivityRecord.enter_ts_ms >= resolved_from,
            ActivityRecord.enter_ts_ms <= resolved_to,
        )
        .order_by(ActivityRecord.enter_ts_ms.asc())
        .all()
    )

    bucket_data: dict[int, dict] = {}
    current = start_dt
    for _ in range(bucket_count):
        next_dt = _bucket_end(current, bucket)
        start_ms = int(current.timestamp() * 1000)
        bucket_data[start_ms] = {
            "start": start_ms,
            "end": int(next_dt.timestamp() * 1000),
            "count": 0,
            "total_duration_s": 0.0,
            "counts_by_zone": {},
            "counts_by_cat": {},
        }
        current = next_dt

    total_duration = 0.0
    counts_by_zone: dict[str, int] = {}
    counts_by_cat: dict[str, int] = {}
    for record in records:
        bucket_start = _bucket_start(beijing_datetime(record.enter_ts_ms), bucket)
        bucket_ms = int(bucket_start.timestamp() * 1000)
        target = bucket_data.get(bucket_ms)
        if target is None:
            continue
        duration = float(record.duration_s or 0.0)
        cat_key = record.cat_id or "unknown"
        target["count"] += 1
        target["total_duration_s"] += duration
        target["counts_by_zone"][record.zone] = target["counts_by_zone"].get(record.zone, 0) + 1
        target["counts_by_cat"][cat_key] = target["counts_by_cat"].get(cat_key, 0) + 1
        total_duration += duration
        counts_by_zone[record.zone] = counts_by_zone.get(record.zone, 0) + 1
        counts_by_cat[cat_key] = counts_by_cat.get(cat_key, 0) + 1

    buckets = [
        ActivityBucketOut(
            bucket_start_ts_ms=item["start"],
            bucket_end_ts_ms=item["end"],
            count=item["count"],
            total_duration_s=round(item["total_duration_s"], 1),
            counts_by_zone=item["counts_by_zone"],
            counts_by_cat=item["counts_by_cat"],
        )
        for item in bucket_data.values()
    ]
    return ActivitySummaryOut(
        from_ts_ms=resolved_from,
        to_ts_ms=resolved_to,
        bucket=bucket,
        total_count=len(records),
        total_duration_s=round(total_duration, 1),
        counts_by_zone=counts_by_zone,
        counts_by_cat=counts_by_cat,
        buckets=buckets,
    )
