import asyncio
from datetime import datetime, timezone

from fastapi import WebSocket, WebSocketDisconnect, status

from exceptions.security import InvalidTokenError, TokenExpiredError
from schemas.user_activity import UpdateUserActivitySchema
from user_activity.interfaces import (
    UserActivityRepoInterface,
    UserActivityServiceInterface,
    UserActivityWebSocketManagerInterface,
)


class UserActivityService(UserActivityServiceInterface):
    def __init__(
        self,
        activity_repo: UserActivityRepoInterface,
        manager: UserActivityWebSocketManagerInterface,
        jwt_auth_manager,
        auth_timeout: float = 30.0,
    ) -> None:
        self.activity_repo = activity_repo
        self.manager = manager
        self.jwt_auth_manager = jwt_auth_manager
        self.auth_timeout = auth_timeout

    async def process(self, websocket: WebSocket) -> None:
        await websocket.accept()

        try:
            payload = await asyncio.wait_for(
                websocket.receive_json(),
                timeout=self.auth_timeout,
            )
        except (asyncio.TimeoutError, ValueError):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        token = payload.get("token") if isinstance(payload, dict) else None
        if not token:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        try:
            token_data = self.jwt_auth_manager.decode_access_token(token)
        except (TokenExpiredError, InvalidTokenError):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        if not isinstance(token_data, dict):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        user_id = token_data.get("user_id")
        email = token_data.get("email")

        if user_id is None:
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        try:
            user_id = int(user_id)
        except (TypeError, ValueError):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return

        now = datetime.now(timezone.utc)
        user_activity = await self.activity_repo.update_user_activity(
            UpdateUserActivitySchema(
                user_id=user_id,
                email=email,
                status="online",
                connected_at=now,
            )
        )

        await self.manager.connect(websocket, user_activity)

        active_users = await self.activity_repo.get_all_active_users()
        await self.manager.send_personal_message(
            {
                "event": "online_users",
                "users": [u.model_dump(mode="json") for u in active_users],
            },
            user_id=user_id,
        )

        try:
            while True:
                await websocket.receive_json()
        except WebSocketDisconnect:
            await self.manager.disconnect(user_id, websocket)
            await self.activity_repo.update_user_activity(
                UpdateUserActivitySchema(
                    user_id=user_id,
                    status="offline",
                    disconnected_at=datetime.now(timezone.utc),
                )
            )
