import asyncio
from datetime import datetime, timezone

from fastapi import WebSocket, WebSocketDisconnect, status
from pydantic import ValidationError

from schemas.user_activity import UpdateUserActivitySchema, AuthHandShake, UserActivitySchema, OnlineUsersEventSchema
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
            db (AsyncSession): Database session used while handling the connection.
            websocket (WebSocket): The incoming WebSocket connection.

        Returns:
            None
        """
        await websocket.accept()

        try:
            first = await asyncio.wait_for(websocket.receive_json(), 30)
            handshake = AuthHandShake.model_validate(first)

            data = self.jwt_auth_manager.decode_access_token(handshake.token)

        except (asyncio.TimeoutError, ValidationError, TokenExpiredError, InvalidTokenError):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        try:
            if "user_id" not in data:
                await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
                return

            user_data = UpdateUserActivitySchema(
                user_id=data["user_id"],
                status="online",
                connected_at=datetime.now(),
            )
            user_activity = await self.activity_repo.update_user_activity(user_data)
            await self.activity_ws_manager.connect(websocket, user_activity)

            online_users = await self.activity_repo.get_all_active_users()
            message = OnlineUsersEventSchema(
                users=online_users,
            )

            await self.activity_ws_manager.send_personal_message(
                message=message.model_dump(mode="json"),
                user_id=user_data.user_id,
            )
        except Exception as e:
            raise e

        while True:
            try:
                await websocket.receive_json()
            except WebSocketDisconnect:
                await self.activity_ws_manager.disconnect(
                    user_id=user_data.user_id,
                    websocket=websocket
                )
                user_activity.status = "offline"
                user_activity.disconnected_at = datetime.now()
                await self.activity_repo.update_user_activity(user_activity)
                break
