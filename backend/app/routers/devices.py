import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AutoRule, ControlCommand, Device, DeviceAuthorization, DeviceLimit
from ..schemas import (
    AuthorizationUpdate,
    AutoRuleCreate,
    AutoRuleOut,
    AutoRuleUpdate,
    CommandOut,
    CommandRequest,
    DeviceLimitOut,
    DeviceLimitUpdate,
    DeviceOut,
)
from ..services.device_manager import execute_command

router = APIRouter(prefix="/api/devices", tags=["devices"])
rules_router = APIRouter(prefix="/api/auto-rules", tags=["devices"])


def _to_device_out(device: Device, auth: DeviceAuthorization | None) -> DeviceOut:
    return DeviceOut(
        id=device.id,
        name=device.name,
        device_type=device.device_type,
        online=bool(device.online),
        state=dict(device.state or {}),
        authorized=bool(auth.authorized) if auth else False,
        created_ts_ms=device.created_ts_ms,
    )


@router.get("", response_model=list[DeviceOut])
def list_devices(db: Session = Depends(get_db)):
    devices = db.query(Device).order_by(Device.id).all()
    auths = {a.device_id: a for a in db.query(DeviceAuthorization).all()}
    return [_to_device_out(d, auths.get(d.id)) for d in devices]


@router.patch("/{device_id}/authorization", response_model=DeviceOut)
def update_authorization(device_id: str, payload: AuthorizationUpdate, db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="device not found")
    auth = db.get(DeviceAuthorization, device_id)
    if not auth:
        auth = DeviceAuthorization(
            device_id=device_id, authorized=payload.authorized, updated_ts_ms=int(time.time() * 1000)
        )
        db.add(auth)
    else:
        auth.authorized = payload.authorized
        auth.updated_ts_ms = int(time.time() * 1000)
    db.commit()
    db.refresh(auth)
    return _to_device_out(device, auth)


@router.get("/{device_id}/limits", response_model=DeviceLimitOut)
def get_device_limits(device_id: str, db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="device not found")
    row = db.get(DeviceLimit, device_id)
    if not row:
        return DeviceLimitOut(device_id=device_id, daily_operation_limit=None, single_feed_limit=None, updated_ts_ms=0)
    return DeviceLimitOut(
        device_id=row.device_id,
        daily_operation_limit=row.daily_operation_limit,
        single_feed_limit=row.single_feed_limit,
        updated_ts_ms=row.updated_ts_ms,
    )


@router.patch("/{device_id}/limits", response_model=DeviceLimitOut)
def update_device_limits(device_id: str, payload: DeviceLimitUpdate, db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="device not found")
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
        updated_ts_ms=row.updated_ts_ms,
    )


@router.post("/{device_id}/commands", response_model=CommandOut, status_code=201)
def send_command(device_id: str, payload: CommandRequest, db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="device not found")
    command, ok, reason = execute_command(db, device, payload.command, payload.params, source="manual")
    if not ok:
        raise HTTPException(status_code=409, detail=reason)
    return command


@router.get("/{device_id}/commands", response_model=list[CommandOut])
def list_commands(device_id: str, limit: int = 50, db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="device not found")
    return (
        db.query(ControlCommand)
        .filter(ControlCommand.device_id == device_id)
        .order_by(ControlCommand.issued_ts_ms.desc())
        .limit(limit)
        .all()
    )


@rules_router.get("", response_model=list[AutoRuleOut])
def list_auto_rules(db: Session = Depends(get_db)):
    return db.query(AutoRule).order_by(AutoRule.id).all()


@rules_router.post("", response_model=AutoRuleOut, status_code=201)
def create_auto_rule(payload: AutoRuleCreate, db: Session = Depends(get_db)):
    device = db.get(Device, payload.device_id)
    if not device:
        raise HTTPException(status_code=404, detail="device not found")
    rule = AutoRule(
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
def get_auto_rule(rule_id: int, db: Session = Depends(get_db)):
    rule = db.get(AutoRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="rule not found")
    return rule


@rules_router.patch("/{rule_id}", response_model=AutoRuleOut)
def update_auto_rule(rule_id: int, payload: AutoRuleUpdate, db: Session = Depends(get_db)):
    rule = db.get(AutoRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="rule not found")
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
def delete_auto_rule(rule_id: int, db: Session = Depends(get_db)):
    rule = db.get(AutoRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="rule not found")
    db.delete(rule)
    db.commit()
    return None
