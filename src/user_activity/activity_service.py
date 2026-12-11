import asyncio
from datetime import datetime, timezone

from fastapi import WebSocket, WebSocketDisconnect, status

from schemas.user_activity import UpdateUserActivitySchema
from security.interfaces import JWTAuthManagerInterface
from exceptions import BaseSecurityError
from user_activity.interfaces import (
    UserActivityServiceInterface,
    UserActivityWebSocketManagerInterface,
    UserActivityRepoInterface,
)


class UserActivityService(UserActivityServiceInterface):
    """Coordinates authentication and lifecycle handling for user activity WebSocket connections."""

    def __init__(
        self,
        manager: UserActivityWebSocketManagerInterface,
        activity_repo: UserActivityRepoInterface,
        jwt_auth_manager: JWTAuthManagerInterface,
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

        try:
            auth_data = await asyncio.wait_for(websocket.receive_json(), timeout=30)
        except asyncio.TimeoutError:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        if not isinstance(auth_data, dict):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        token = auth_data.get("token")
        if not token:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        try:
            token_data = self.jwt_auth_manager.decode_access_token(token=token)
            user_id = token_data.get("user_id")
            if not isinstance(user_id, int):
                raise BaseSecurityError()
        except BaseSecurityError:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        user_update_schema = UpdateUserActivitySchema(
            user_id=user_id, status="online", connected_at=datetime.now(timezone.utc)
        )
        user_updated_data = await self.activity_repo.update_user_activity(
            user_update_schema
        )
        await self.activity_ws_manager.connect(websocket, user_updated_data)
        online_users = await self.activity_repo.get_all_active_users()
        await self.activity_ws_manager.send_personal_message(
            message={
                "event": "online_users",
                "users": [
                    user_data.model_dump(mode="json") for user_data in online_users
                ],
            },
            user_id=user_id,
        )

        try:
            while True:
                await websocket.receive_json()
        except WebSocketDisconnect:
            await self.activity_ws_manager.disconnect(
                user_id=user_id, websocket=websocket
            )
            if user_id not in self.activity_ws_manager.active_connections:
                await self.activity_repo.update_user_activity(
                    UpdateUserActivitySchema(
                        user_id=user_id,
                        status="offline",
                        disconnected_at=datetime.now(timezone.utc),
                    )
                )
