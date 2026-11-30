from asyncio import Lock
from contextlib import suppress
from typing import Dict, List, Optional

from fastapi import WebSocket, WebSocketDisconnect

from schemas.user_activity import UserActivitySchema
from user_activity.interfaces import UserActivityWebSocketManagerInterface


class UserActivityWebSocketManager(UserActivityWebSocketManagerInterface):
    """In-memory implementation of the WebSocket connection manager for user activity tracking."""

    def __init__(self) -> None:
        """Initialize the shared activity lock and the mapping of active connections."""
        self.active_connections: Dict[int, List[WebSocket]] = {}
        self._activity_lock = Lock()

    @property
    def activity_lock(self) -> Lock:
        """Return the shared lock for connection and presence updates."""
        return self._activity_lock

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
        connections = self.active_connections.setdefault(user_data.user_id, [])
        connections.append(websocket)
        if len(connections) == 1:
            await self._broadcast(
                {"event": "user_connected", "user": user_data.model_dump(mode="json")},
                exclude=user_data.user_id,
            )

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
        connections = self.active_connections.get(user_id)
        if not connections or websocket not in connections:
            return

        connections.remove(websocket)
        if not connections:
            del self.active_connections[user_id]
            await self._broadcast({"event": "user_disconnected", "user_id": user_id})

    async def _broadcast(self, message: dict, exclude: Optional[int] = None) -> None:
        """
        Send a message to all connected users, optionally skipping one user.

        Args:
            message (dict): The message payload to broadcast.
            exclude (Optional[int]): User ID to exclude from the broadcast, if any.

        Returns:
            None
        """
        for user_id in tuple(self.active_connections):
            if user_id != exclude:
                await self.send_personal_message(message, user_id)

    async def send_personal_message(self, message: dict, user_id: int) -> None:
        """
        Send a message to all active connections belonging to a single user.

        Args:
            message (dict): The message payload to send.
            user_id (int): The ID of the target user.

        Returns:
            None
        """
        for websocket in tuple(self.active_connections.get(user_id, ())):
            with suppress(WebSocketDisconnect, OSError):
                await websocket.send_json(message)
