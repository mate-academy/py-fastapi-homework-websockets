from typing import Any, Dict, List, Optional

from fastapi import WebSocket

from schemas.user_activity import UserActivitySchema
from user_activity.interfaces import UserActivityWebSocketManagerInterface


class UserActivityWebSocketManager(UserActivityWebSocketManagerInterface):
    def __init__(self) -> None:
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(
        self, websocket: WebSocket, user_data: UserActivitySchema
    ) -> None:
        user_id = user_data.user_id
        is_first_connection = (
            user_id not in self.active_connections
            or len(self.active_connections[user_id]) == 0
        )

        self.active_connections.setdefault(user_id, []).append(websocket)

        if is_first_connection:
            await self._broadcast(
                {
                    "event": "user_connected",
                    "user": user_data.model_dump(mode="json"),
                },
                exclude=user_id,
            )

    async def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        sockets = self.active_connections.get(user_id)
        if not sockets:
            return

        if websocket in sockets:
            sockets.remove(websocket)

        if not sockets:
            self.active_connections.pop(user_id, None)
            await self._broadcast(
                {
                    "event": "user_disconnected",
                    "user_id": user_id,
                }
            )

    async def _broadcast(
        self, message: Dict[str, Any], exclude: Optional[int] = None
    ) -> None:
        for uid, sockets in list(self.active_connections.items()):
            if exclude is not None and uid == exclude:
                continue
            for ws in list(sockets):
                await ws.send_json(message)

    async def send_personal_message(
        self, message: Dict[str, Any], user_id: int
    ) -> None:
        sockets = self.active_connections.get(user_id, [])
        for ws in list(sockets):
            await ws.send_json(message)
