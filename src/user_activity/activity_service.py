import asyncio
from contextlib import suppress
from datetime import datetime, timezone
from typing import Optional

from fastapi import WebSocket, WebSocketDisconnect, status

from schemas.user_activity import UpdateUserActivitySchema
from security.interfaces import JWTAuthManagerInterface
from exceptions import TokenExpiredError, InvalidTokenError, UserActivityNotFoundError
from user_activity.interfaces import (
    UserActivityServiceInterface,
    UserActivityWebSocketManagerInterface,
    UserActivityRepoInterface
)


AUTH_TIMEOUT = 30.0


class UserActivityService(UserActivityServiceInterface):
    """Coordinates authentication and lifecycle handling for user activity WebSocket connections."""

    def __init__(
            self,
            manager: UserActivityWebSocketManagerInterface,
            activity_repo: UserActivityRepoInterface,
            jwt_auth_manager: JWTAuthManagerInterface
    ) -> None:
        """
        Initialize the service with its collaborating components.

        Args:
            manager (UserActivityWebSocketManagerInterface): Manager responsible for tracking
                active WebSocket connections and broadcasting events.
            activity_repo (UserActivityRepoInterface): Repository used to persist user activity state.
            jwt_auth_manager (JWTAuthManagerInterface): Manager used to decode and validate access tokens.
        """
        self.activity_ws_manager = manager
        self.activity_repo = activity_repo
        self.jwt_auth_manager = jwt_auth_manager

    async def process(self, websocket: WebSocket) -> None:
        """
        Handle the full lifecycle of a single user activity WebSocket connection.

        Accepts the connection, authenticates the user via a token sent as the
        first message, registers the connection, broadcasts online status,
        and cleans up (marking the user offline) once the connection closes.

        Args:
            websocket (WebSocket): The incoming WebSocket connection.

        Returns:
            None
        """
        await websocket.accept()

        user_id = await self._authenticate(websocket)
        if user_id is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        try:
            user = await self.activity_repo.update_user_activity(
                UpdateUserActivitySchema(
                    user_id=user_id,
                    status="online",
                    connected_at=datetime.now(timezone.utc)
                )
            )
        except UserActivityNotFoundError:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        try:
            await self.activity_ws_manager.connect(websocket, user)

            active_users = await self.activity_repo.get_all_active_users()
            await self.activity_ws_manager.send_personal_message(
                {
                    "event": "online_users",
                    "users": [item.model_dump(mode="json") for item in active_users]
                },
                user_id
            )

            while True:
                with suppress(ValueError, KeyError):
                    await websocket.receive_json()
        except WebSocketDisconnect:
            pass
        finally:
            await self._cleanup(user_id, websocket)

    async def _authenticate(self, websocket: WebSocket) -> Optional[int]:
        """
        Read the first message and return the user ID from its access token.

        Args:
            websocket (WebSocket): The accepted WebSocket connection.

        Returns:
            Optional[int]: The user ID, or None if authentication failed.
        """
        try:
            message = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT)
            payload = self.jwt_auth_manager.decode_access_token(message["token"])
        except (
                asyncio.TimeoutError,
                KeyError,
                TypeError,
                ValueError,
                TokenExpiredError,
                InvalidTokenError
        ):
            return None

        return payload.get("user_id")

    async def _cleanup(self, user_id: int, websocket: WebSocket) -> None:
        """
        Unregister the connection and mark the user offline if it was the last one.

        Args:
            user_id (int): The ID of the disconnected user.
            websocket (WebSocket): The closed WebSocket connection.

        Returns:
            None
        """
        await self.activity_ws_manager.disconnect(user_id, websocket)

        if user_id not in self.activity_ws_manager.active_connections:
            with suppress(UserActivityNotFoundError):
                await self.activity_repo.update_user_activity(
                    UpdateUserActivitySchema(
                        user_id=user_id,
                        status="offline",
                        disconnected_at=datetime.now(timezone.utc)
                    )
                )
