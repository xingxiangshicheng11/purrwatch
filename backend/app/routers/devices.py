import time
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AutoRule, ControlCommand, Device, DeviceAuthorization
from ..schemas import (
    AuthorizationUpdate,
    AutoRuleOut,
    CommandOut,
    CommandRequest,
    DeviceOut,
)
from ..services.device_manager import apply_device_command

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
        auth = DeviceAuthorization(device_id=device_id, authorized=payload.authorized, updated_ts_ms=int(time.time() * 1000))
        db.add(auth)
    else:
        auth.authorized = payload.authorized
        auth.updated_ts_ms = int(time.time() * 1000)
    db.commit()
    db.refresh(auth)
    return _to_device_out(device, auth)


@router.post("/{device_id}/commands", response_model=CommandOut, status_code=201)
def send_command(device_id: str, payload: CommandRequest, db: Session = Depends(get_db)):
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=404, detail="device not found")
    now = int(time.time() * 1000)
    command_id = f"cmd-{uuid.uuid4().hex[:10]}"
    new_state = apply_device_command(device.device_type, device.state, payload.command, payload.params)
    device.state = new_state
    command = ControlCommand(
        command_id=command_id,
        device_id=device_id,
        command=payload.command,
        params=payload.params,
        status="success",
        message="demo command applied",
        issued_ts_ms=now,
        acked_ts_ms=now + 180,
    )
    db.add(command)
    db.commit()
    db.refresh(command)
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
