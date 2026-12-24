from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..auth import get_user_from_token
from ..database import SessionLocal
from ..ws_manager import manager

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/events")
async def events_socket(websocket: WebSocket):
    token = websocket.query_params.get("token")
    with SessionLocal() as db:
        user = get_user_from_token(db, token)
    if user is None:
        await websocket.close(code=4401)
        return
    await manager.connect(websocket, user.id)
    try:
        while True:
            message = await websocket.receive_text()
            await websocket.send_json({"type": "pong", "echo": message})
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)
