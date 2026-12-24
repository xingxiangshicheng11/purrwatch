import asyncio
from typing import Any

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self.connections: dict[WebSocket, int] = {}
        self.loop: asyncio.AbstractEventLoop | None = None

    async def connect(self, websocket: WebSocket, user_id: int) -> None:
        await websocket.accept()
        self.connections[websocket] = user_id
        if self.loop is None:
            self.loop = asyncio.get_running_loop()

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.pop(websocket, None)

    async def broadcast(self, message: dict[str, Any], user_id: int | None = None) -> None:
        dead: list[WebSocket] = []
        for connection, owner_id in list(self.connections.items()):
            if user_id is not None and owner_id != user_id:
                continue
            try:
                await connection.send_json(message)
            except Exception:
                dead.append(connection)
        for connection in dead:
            self.disconnect(connection)

    def broadcast_sync(self, message: dict[str, Any], user_id: int | None = None) -> None:
        if not self.connections or self.loop is None or not self.loop.is_running():
            return
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(message, user_id), self.loop)
        except Exception:
            return


manager = ConnectionManager()
