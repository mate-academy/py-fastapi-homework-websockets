import asyncio
from datetime import datetime, timezone

from fastapi import WebSocket, WebSocketDisconnect, status
from fastapi.encoders import jsonable_encoder

from schemas.user_activity import UpdateUserActivitySchema
from security.interfaces import JWTAuthManagerInterface
from exceptions import TokenExpiredError, InvalidTokenError
from user_activity.interfaces import (
    UserActivityServiceInterface,
    UserActivityWebSocketManagerInterface,
    UserActivityRepoInterface
)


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
            manager (UserActivityWebSocketManagerInterface): Manager responsible for tracking1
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
            auth_message = await asyncio.wait_for(
                websocket.receive_json(), timeout=30
            )
        except asyncio.TimeoutError:
            await websocket.close(status.WS_1008_POLICY_VIOLATION)
            return

        token = auth_message.get("token")
        if not token:
            await websocket.close(status.WS_1008_POLICY_VIOLATION)
            return

        try:
            payload = self.jwt_auth_manager.decode_access_token(token)
            user_id = payload.get("user_id")
            if not user_id:
                await websocket.close(status.WS_1008_POLICY_VIOLATION)
                return
        except TokenExpiredError:
            await websocket.close(status.WS_1008_POLICY_VIOLATION)
            return
        except InvalidTokenError:
            await websocket.close(status.WS_1008_POLICY_VIOLATION)
            return

        connected_at = datetime.now(timezone.utc)
        user_data_to_update = UpdateUserActivitySchema(
            user_id=user_id,
            status="online",
            connected_at=connected_at
        )
        user_data = await self.activity_repo.update_user_activity(user_data_to_update)
        await self.activity_ws_manager.connect(websocket, user_data)
        all_online_users = await self.activity_repo.get_all_active_users()
        message = {
            "event": "online_users",
            "users": jsonable_encoder(all_online_users)
        }
        await self.activity_ws_manager.send_personal_message(message, user_id)

        try:
            while True:
                await websocket.receive_json()
        except WebSocketDisconnect:
            print("Client Disconnected")
            await self.activity_ws_manager.disconnect(user_id, websocket)
            disconnected_at = datetime.now(timezone.utc)
            user_data_to_update = UpdateUserActivitySchema(
                user_id=user_id,
                status="offline",
                disconnected_at=disconnected_at
            )
            await self.activity_repo.update_user_activity(user_data_to_update)
        except Exception as exc:
            print(f"Unexpected error: {exc}")
            await websocket.close(code=1011)
