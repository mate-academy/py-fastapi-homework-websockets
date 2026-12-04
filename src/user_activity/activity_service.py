import asyncio
from datetime import datetime, timezone

from fastapi import WebSocket, WebSocketDisconnect, status

from exceptions import InvalidTokenError, TokenExpiredError
from schemas.user_activity import UpdateUserActivitySchema
from security.interfaces import JWTAuthManagerInterface
from user_activity.interfaces import (
    UserActivityRepoInterface,
    UserActivityServiceInterface,
    UserActivityWebSocketManagerInterface,
)

AUTH_TIMEOUT_SECONDS = 30


class UserActivityService(UserActivityServiceInterface):
    def __init__(
        self,
        manager: UserActivityWebSocketManagerInterface,
        activity_repo: UserActivityRepoInterface,
        jwt_auth_manager: JWTAuthManagerInterface,
    ) -> None:
        self.activity_ws_manager = manager
        self.activity_repo = activity_repo
        self.jwt_auth_manager = jwt_auth_manager

    async def _close_policy_violation(self, websocket: WebSocket) -> None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)

    async def _authenticate(self, websocket: WebSocket) -> int | None:
        """Read the first message and return the user_id from its token."""
        try:
            auth_message = await asyncio.wait_for(
                websocket.receive_json(), timeout=AUTH_TIMEOUT_SECONDS
            )
        except (asyncio.TimeoutError, ValueError):
            return None

        if not isinstance(auth_message, dict):
            return None

        token = auth_message.get("token")
        if not token:
            return None

        try:
            payload = self.jwt_auth_manager.decode_access_token(token)
        except (TokenExpiredError, InvalidTokenError):
            return None

        return payload.get("user_id")

    async def process(self, websocket: WebSocket) -> None:
        await websocket.accept()

        try:
            user_id = await self._authenticate(websocket)
        except WebSocketDisconnect:
            return

        if user_id is None:
            await self._close_policy_violation(websocket)
            return

        user_activity = await self.activity_repo.update_user_activity(
            UpdateUserActivitySchema(
                user_id=user_id,
                status="online",
                connected_at=datetime.now(timezone.utc),
            )
        )
        await self.activity_ws_manager.connect(websocket, user_activity)

        online_users = await self.activity_repo.get_all_active_users()
        await self.activity_ws_manager.send_personal_message(
            {
                "event": "online_users",
                "users": [
                    user.model_dump(mode="json") for user in online_users
                ],
            },
            user_id,
        )

        try:
            while True:
                try:
                    await websocket.receive_json()
                except ValueError:
                    continue
        except WebSocketDisconnect:
            pass
        finally:
            await self.activity_ws_manager.disconnect(user_id, websocket)
            await self.activity_repo.update_user_activity(
                UpdateUserActivitySchema(
                    user_id=user_id,
                    status="offline",
                    disconnected_at=datetime.now(timezone.utc),
                )
            )
