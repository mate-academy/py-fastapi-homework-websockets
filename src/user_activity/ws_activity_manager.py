from typing import Dict, List, Optional

from fastapi import WebSocket, WebSocketDisconnect

from schemas.user_activity import UserActivitySchema
from user_activity.interfaces import UserActivityWebSocketManagerInterface


class UserActivityWebSocketManager(UserActivityWebSocketManagerInterface):
    def __init__(self) -> None:
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(
        self, websocket: WebSocket, user_data: UserActivitySchema
    ) -> None:
        connections = self.active_connections.setdefault(
            user_data.user_id, []
        )
        is_first_connection = not connections
        connections.append(websocket)

        if is_first_connection:
            await self._broadcast(
                {
                    "event": "user_connected",
                    "user": user_data.model_dump(mode="json"),
                },
                exclude=user_data.user_id,
            )

    async def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        connections = self.active_connections.get(user_id)
        if connections is None:
            return

        if websocket in connections:
            connections.remove(websocket)

        if not connections:
            del self.active_connections[user_id]
            await self._broadcast(
                {"event": "user_disconnected", "user_id": user_id}
            )

    async def _broadcast(
        self, message: dict, exclude: Optional[int] = None
    ) -> None:
        for user_id in list(self.active_connections):
            if user_id == exclude:
                continue
            await self.send_personal_message(message, user_id)

    async def send_personal_message(self, message: dict, user_id: int) -> None:
        for websocket in list(self.active_connections.get(user_id, [])):
            try:
                await websocket.send_json(message)
            except (WebSocketDisconnect, RuntimeError):
                continue
