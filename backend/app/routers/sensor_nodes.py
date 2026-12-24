import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models import SensorNode, User
from ..schemas import SensorNodeCreate, SensorNodeOut, SensorNodeUpdate

router = APIRouter(prefix="/api/sensor-nodes", tags=["sensor-nodes"])


def _get_owned_node(db: Session, node_id: str, user_id: int) -> SensorNode:
    node = db.get(SensorNode, node_id)
    if not node or node.owner_id != user_id:
        raise HTTPException(status_code=404, detail="sensor node not found")
    return node


@router.get("", response_model=list[SensorNodeOut])
def list_sensor_nodes(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(SensorNode).filter(SensorNode.owner_id == current_user.id).order_by(SensorNode.node_id).all()


@router.post("", response_model=SensorNodeOut, status_code=201)
def create_sensor_node(
    payload: SensorNodeCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    node_id = payload.node_id.strip()
    if db.get(SensorNode, node_id) is not None:
        raise HTTPException(status_code=409, detail="sensor node id already exists")
    now = int(time.time() * 1000)
    node = SensorNode(
        node_id=node_id,
        owner_id=current_user.id,
        name=payload.name.strip() if isinstance(payload.name, str) and payload.name.strip() else None,
        location=payload.location.strip() if isinstance(payload.location, str) and payload.location.strip() else None,
        online=False,
        last_seen_ts_ms=None,
        sampling_mode="normal",
        updated_ts_ms=now,
    )
    db.add(node)
    db.commit()
    db.refresh(node)
    return node


@router.get("/{node_id}", response_model=SensorNodeOut)
def get_sensor_node(
    node_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_owned_node(db, node_id, current_user.id)


@router.patch("/{node_id}", response_model=SensorNodeOut)
def update_sensor_node(
    node_id: str,
    payload: SensorNodeUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    node = _get_owned_node(db, node_id, current_user.id)
    fields = payload.model_fields_set
    if "name" in fields:
        node.name = payload.name.strip() if isinstance(payload.name, str) and payload.name.strip() else None
    if "location" in fields:
        node.location = (
            payload.location.strip() if isinstance(payload.location, str) and payload.location.strip() else None
        )
    node.updated_ts_ms = int(time.time() * 1000)
    db.commit()
    db.refresh(node)
    return node
