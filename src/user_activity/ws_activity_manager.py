from fastapi import WebSocket
from typing import Dict, List

from schemas.user_activity import UserActivitySchema, UserConnectedEventSchema, UserDisconnectedEventSchema
from user_activity.interfaces import UserActivityWebSocketManagerInterface


class UserActivityWebSocketManager(UserActivityWebSocketManagerInterface):
    """In-memory implementation of the WebSocket connection manager for user activity tracking."""

    def __init__(self) -> None:
        """Initialize an empty mapping of user IDs to their active WebSocket connections."""
        self.active_connections: Dict[int, List[WebSocket]] = {}

    async def connect(self, websocket: WebSocket, user_data: UserActivitySchema) -> None:
        """
        Register a new WebSocket connection for a user and broadcast a
        "user_connected" event if this is the user's first active connection.

        Args:
            websocket (WebSocket): The WebSocket connection to register.
            user_data (UserActivitySchema): The connecting user's activity data.

        Returns:
            None
        """
        if user_data.user_id in self.active_connections and len(self.active_connections[user_data.user_id]):
            self.active_connections[user_data.user_id].append(websocket)
        else:
            await self._broadcast(
                UserConnectedEventSchema(user=user_data).model_dump(mode="json"),
                exclude=user_data.user_id,
            )
            self.active_connections[user_data.user_id] = [websocket]

    async def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        """
        Remove a WebSocket connection for a user and broadcast a
        "user_disconnected" event once the user has no active connections left.

        Args:
            user_id (int): The ID of the disconnecting user.
            websocket (WebSocket): The WebSocket connection to remove.

        Returns:
            None
        """
        if user_id in self.active_connections:
            self.active_connections[user_id].remove(websocket)
            if not len(self.active_connections[user_id]):
                del self.active_connections[user_id]
                await self._broadcast(
                    UserDisconnectedEventSchema(user_id=user_id).model_dump(mode="json"),
                )

    async def _broadcast(self, message: dict, exclude: int | None = None) -> None:
        """
        Send a message to all connected users, optionally skipping one user.

        Args:
            message (dict): The message payload to broadcast.
            exclude (Optional[int]): User ID to exclude from the broadcast, if any.

        Returns:
            None
        """
        connections = {
            user_id: websockets.copy()
            for user_id, websockets in self.active_connections.items()
            if user_id != exclude
        }
        for user_id, websockets in connections.items():
            for websocket in websockets:
                try:
                    await websocket.send_json(message)
                except Exception:
                    await self.disconnect(user_id, websocket)

    async def send_personal_message(self, message: dict, user_id: int) -> None:
        """
        Send a message to all active connections belonging to a single user.

        Args:
            message (dict): The message payload to send.
            user_id (int): The ID of the target user.

        Returns:
            None
        """
        for websocket in self.active_connections[user_id].copy():
            try:
                await websocket.send_json(message)
            except Exception:
                await self.disconnect(user_id, websocket)
