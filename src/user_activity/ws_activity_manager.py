from fastapi import WebSocket
from typing import Dict, List

from schemas.user_activity import UserActivitySchema
from user_activity.interfaces import UserActivityWebSocketManagerInterface


class UserActivityWebSocketManager(UserActivityWebSocketManagerInterface):
    """In-memory implementation of the WebSocket connection manager for user activity tracking."""

    def __init__(self) -> None:
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, user_data: UserActivitySchema) -> None:
        connections = self.active_connections.setdefault(user_data.user_id, [])
        is_first_connection = len(connections) == 0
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

    async def _broadcast(self, message: dict, exclude: int = None) -> None:
        for user_id, connections in list(self.active_connections.items()):
            if exclude is not None and user_id == exclude:
                continue
            for ws in list(connections):
                await ws.send_json(message)

    async def send_personal_message(self, message: dict, user_id: int) -> None:
        for ws in list(self.active_connections.get(user_id, [])):
            await ws.send_json(message)
