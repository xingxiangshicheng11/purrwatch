import time
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import AutoRule, ControlCommand, Device, DeviceAuthorization, DeviceLimit, User
from ..schemas import (
    AuthorizationUpdate,
    AutoRuleCreate,
    AutoRuleOut,
    AutoRuleUpdate,
    CommandOut,
    CommandRequest,
    DeviceCreate,
    DeviceLimitOut,
    DeviceLimitUpdate,
    DeviceOut,
    DeviceUpdate,
)
from ..services.device_manager import count_device_used_today, execute_command
from ..services.time_utils import beijing_date_bounds_ms

router = APIRouter(prefix="/api/devices", tags=["devices"])
rules_router = APIRouter(prefix="/api/auto-rules", tags=["devices"])


def _to_device_out(device: Device, auth: DeviceAuthorization | None) -> DeviceOut:
    return DeviceOut(
        id=device.id,
        name=device.name,
        device_type=device.device_type,
        room=device.room,
        brand=device.brand,
        model=device.model,
        online=bool(device.online),
        state=dict(device.state or {}),
        authorized=bool(auth.authorized) if auth else False,
        created_ts_ms=device.created_ts_ms,
    )


def _clean_required(value: str, field: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail=f"{field} must not be empty")
    return cleaned


def _generate_device_id(db: Session) -> str:
    while True:
        candidate = f"dev-{uuid.uuid4().hex[:10]}"
        if db.get(Device, candidate) is None:
            return candidate


def _get_owned_device(db: Session, device_id: str, user_id: int) -> Device:
    device = db.get(Device, device_id)
    if not device or device.owner_id != user_id:
        raise HTTPException(status_code=404, detail="device not found")
    return device


def _get_owned_rule(db: Session, rule_id: int, user_id: int) -> AutoRule:
    rule = db.get(AutoRule, rule_id)
    if not rule or rule.owner_id != user_id:
        raise HTTPException(status_code=404, detail="rule not found")
    return rule


@router.get("", response_model=list[DeviceOut])
def list_devices(
    room: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Device).filter(Device.owner_id == current_user.id)
    if room:
        query = query.filter(Device.room == room)
    devices = query.order_by(Device.id).all()
    auths = {a.device_id: a for a in db.query(DeviceAuthorization).all()}
    return [_to_device_out(d, auths.get(d.id)) for d in devices]


@router.post("", response_model=DeviceOut, status_code=201)
def create_device(
    payload: DeviceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    name = _clean_required(payload.name, "name")
    device_type = _clean_required(payload.device_type, "device_type")
    device_id = payload.id or _generate_device_id(db)
    if db.get(Device, device_id) is not None:
        raise HTTPException(status_code=409, detail="device id already exists")
    now = int(time.time() * 1000)
    device = Device(
        id=device_id,
        owner_id=current_user.id,
        name=name,
        device_type=device_type,
        room=payload.room.strip() if isinstance(payload.room, str) and payload.room.strip() else None,
        brand=payload.brand.strip() if isinstance(payload.brand, str) and payload.brand.strip() else None,
        model=payload.model.strip() if isinstance(payload.model, str) and payload.model.strip() else None,
        online=payload.online,
        state=dict(payload.state),
        last_seen_ts_ms=now if payload.online else None,
        created_ts_ms=now,
    )
    auth = DeviceAuthorization(device_id=device_id, authorized=payload.authorized, updated_ts_ms=now)
    db.add(device)
    db.add(auth)
    db.commit()
    db.refresh(device)
    db.refresh(auth)
    return _to_device_out(device, auth)


@router.get("/{device_id}", response_model=DeviceOut)
def get_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = _get_owned_device(db, device_id, current_user.id)
    auth = db.get(DeviceAuthorization, device_id)
    return _to_device_out(device, auth)


@router.put("/{device_id}", response_model=DeviceOut)
@router.patch("/{device_id}", response_model=DeviceOut)
def update_device(
    device_id: str,
    payload: DeviceUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = _get_owned_device(db, device_id, current_user.id)
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        device.name = _clean_required(payload.name, "name")
    if "device_type" in fields and payload.device_type is not None:
        device.device_type = _clean_required(payload.device_type, "device_type")
    if "room" in fields:
        device.room = payload.room.strip() if isinstance(payload.room, str) and payload.room.strip() else None
    if "brand" in fields:
        device.brand = payload.brand.strip() if isinstance(payload.brand, str) and payload.brand.strip() else None
    if "model" in fields:
        device.model = payload.model.strip() if isinstance(payload.model, str) and payload.model.strip() else None
    if "state" in fields and payload.state is not None:
        device.state = dict(payload.state)
    if "online" in fields and payload.online is not None:
        device.online = payload.online
        if payload.online:
            device.last_seen_ts_ms = int(time.time() * 1000)
    db.commit()
    db.refresh(device)
    auth = db.get(DeviceAuthorization, device_id)
    return _to_device_out(device, auth)


@router.delete("/{device_id}", status_code=204)
def delete_device(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = _get_owned_device(db, device_id, current_user.id)
    db.query(AutoRule).filter(AutoRule.device_id == device_id).delete(synchronize_session=False)
    db.query(ControlCommand).filter(ControlCommand.device_id == device_id).delete(synchronize_session=False)
    db.query(DeviceLimit).filter(DeviceLimit.device_id == device_id).delete(synchronize_session=False)
    db.query(DeviceAuthorization).filter(DeviceAuthorization.device_id == device_id).delete(synchronize_session=False)
    db.delete(device)
    db.commit()
    return None


@router.patch("/{device_id}/authorization", response_model=DeviceOut)
def update_authorization(
    device_id: str,
    payload: AuthorizationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = _get_owned_device(db, device_id, current_user.id)
    auth = db.get(DeviceAuthorization, device_id)
    if not auth:
        auth = DeviceAuthorization(
            device_id=device_id, authorized=payload.authorized, updated_ts_ms=int(time.time() * 1000)
        )
        db.add(auth)
    else:
        auth.authorized = payload.authorized
        auth.updated_ts_ms = int(time.time() * 1000)
    if payload.authorized:
        device.manual_override_ts_ms = None
    db.commit()
    db.refresh(auth)
    return _to_device_out(device, auth)


@router.get("/{device_id}/limits", response_model=DeviceLimitOut)
def get_device_limits(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_owned_device(db, device_id, current_user.id)
    now = int(time.time() * 1000)
    used_today = count_device_used_today(db, device_id, now)
    row = db.get(DeviceLimit, device_id)
    if not row:
        return DeviceLimitOut(
            device_id=device_id,
            daily_operation_limit=None,
            single_feed_limit=None,
            used_today=used_today,
            updated_ts_ms=0,
        )
    return DeviceLimitOut(
        device_id=row.device_id,
        daily_operation_limit=row.daily_operation_limit,
        single_feed_limit=row.single_feed_limit,
        used_today=used_today,
        updated_ts_ms=row.updated_ts_ms,
    )


@router.patch("/{device_id}/limits", response_model=DeviceLimitOut)
def update_device_limits(
    device_id: str,
    payload: DeviceLimitUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_owned_device(db, device_id, current_user.id)
    row = db.get(DeviceLimit, device_id)
    now = int(time.time() * 1000)
    if not row:
        row = DeviceLimit(
            device_id=device_id,
            daily_operation_limit=None,
            single_feed_limit=None,
            updated_ts_ms=now,
        )
        db.add(row)
    if "daily_operation_limit" in payload.model_fields_set:
        row.daily_operation_limit = payload.daily_operation_limit
    if "single_feed_limit" in payload.model_fields_set:
        row.single_feed_limit = payload.single_feed_limit
    row.updated_ts_ms = now
    db.commit()
    db.refresh(row)
    return DeviceLimitOut(
        device_id=row.device_id,
        daily_operation_limit=row.daily_operation_limit,
        single_feed_limit=row.single_feed_limit,
        used_today=count_device_used_today(db, device_id, now),
        updated_ts_ms=row.updated_ts_ms,
    )


@router.post("/{device_id}/commands", response_model=CommandOut, status_code=201)
def send_command(
    device_id: str,
    payload: CommandRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = _get_owned_device(db, device_id, current_user.id)
    command, ok, reason = execute_command(db, device, payload.command, payload.params, source="manual")
    if not ok:
        raise HTTPException(status_code=409, detail=reason)
    return command


@router.get("/{device_id}/commands", response_model=list[CommandOut])
def list_commands(
    device_id: str,
    limit: int = Query(default=50, ge=1, le=500),
    date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _get_owned_device(db, device_id, current_user.id)
    query = db.query(ControlCommand).filter(
        ControlCommand.device_id == device_id, ControlCommand.owner_id == current_user.id
    )
    if date:
        try:
            start_ms, end_ms = beijing_date_bounds_ms(date)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="invalid date") from exc
        query = query.filter(ControlCommand.issued_ts_ms >= start_ms, ControlCommand.issued_ts_ms < end_ms)
    return query.order_by(ControlCommand.issued_ts_ms.desc()).limit(limit).all()


@rules_router.get("", response_model=list[AutoRuleOut])
def list_auto_rules(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(AutoRule).filter(AutoRule.owner_id == current_user.id).order_by(AutoRule.id).all()


@rules_router.post("", response_model=AutoRuleOut, status_code=201)
def create_auto_rule(
    payload: AutoRuleCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    device = db.get(Device, payload.device_id)
    if not device or device.owner_id != current_user.id:
        raise HTTPException(status_code=404, detail="device not found")
    rule = AutoRule(
        owner_id=current_user.id,
        device_id=payload.device_id,
        description=payload.description,
        condition=payload.condition,
        enabled=payload.enabled,
        created_ts_ms=int(time.time() * 1000),
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return rule


@rules_router.get("/{rule_id}", response_model=AutoRuleOut)
def get_auto_rule(
    rule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_owned_rule(db, rule_id, current_user.id)


@rules_router.patch("/{rule_id}", response_model=AutoRuleOut)
def update_auto_rule(
    rule_id: int,
    payload: AutoRuleUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rule = _get_owned_rule(db, rule_id, current_user.id)
    if "description" in payload.model_fields_set and payload.description is not None:
        rule.description = payload.description
    if "condition" in payload.model_fields_set and payload.condition is not None:
        rule.condition = payload.condition
    if "enabled" in payload.model_fields_set and payload.enabled is not None:
        rule.enabled = payload.enabled
    db.commit()
    db.refresh(rule)
    return rule


@rules_router.delete("/{rule_id}", status_code=204)
def delete_auto_rule(
    rule_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rule = _get_owned_rule(db, rule_id, current_user.id)
    db.delete(rule)
    db.commit()
    return None
