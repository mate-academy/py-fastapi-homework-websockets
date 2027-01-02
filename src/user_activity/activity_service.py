import asyncio
from datetime import datetime, timezone
import json
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect, status

from schemas.user_activity import UpdateUserActivitySchema
from security.interfaces import JWTAuthManagerInterface
from exceptions import TokenExpiredError, InvalidTokenError
from user_activity.interfaces import (
    UserActivityServiceInterface,
    UserActivityWebSocketManagerInterface,
    UserActivityRepoInterface,
)


class UserActivityService(UserActivityServiceInterface):
    """Coordinates auth and lifecycle handling for user activity WebSockets."""

    AUTH_TIMEOUT_SECONDS = 5.0
    _user_locks: dict[int, asyncio.Lock] = {}

    def __init__(
        self,
        manager: UserActivityWebSocketManagerInterface,
        activity_repo: UserActivityRepoInterface,
        jwt_auth_manager: JWTAuthManagerInterface,
    ) -> None:
        """
        Initialize the service with its collaborating components.

        Args:
            manager: Manager tracking active sockets and broadcasting events.
            activity_repo: Repository persisting user activity state.
            jwt_auth_manager: Manager decoding and validating access tokens.
        """
        self.activity_ws_manager = manager
        self.activity_repo = activity_repo
        self.jwt_auth_manager = jwt_auth_manager

    @classmethod
    def _extract_token(cls, payload_data: Any) -> str:
        """Extract a JWT token from a JSON dict, JSON string, or plain/Bearer string."""
        if isinstance(payload_data, dict):
            if "token" not in payload_data:
                raise InvalidTokenError("Missing token in payload")
            token = str(payload_data["token"]).strip()
        elif isinstance(payload_data, str):
            text = payload_data.strip()
            if not text:
                raise InvalidTokenError("Empty token payload")
            if text.startswith("{"):
                parsed = json.loads(text)
                return cls._extract_token(parsed)
            token = text
        else:
            raise InvalidTokenError("Unsupported auth payload format")

        if token.lower().startswith("bearer "):
            token = token[7:].strip()

        if not token:
            raise InvalidTokenError("Empty token")
        return token

    async def process(self, websocket: WebSocket) -> None:
        """
        Handle the full lifecycle of a single user activity WebSocket connection.

        Accepts the connection, authenticates the user via a token sent as the
        first message within a timeout, registers the connection, broadcasts
        online status, and cleans up (marking the user offline) once closed.

        Args:
            websocket: Incoming WebSocket connection.
        """
        await websocket.accept()

        user_id: int | None = None
        authenticated = False

        try:
            raw_message = await asyncio.wait_for(
                websocket.receive_json(),
                timeout=self.AUTH_TIMEOUT_SECONDS,
            )
            token = self._extract_token(raw_message)

            payload = self.jwt_auth_manager.decode_access_token(token)
            user_id = int(payload["user_id"])

            async with self._user_locks.setdefault(user_id, asyncio.Lock()):
                connected_at = datetime.now(timezone.utc)
                user_activity = await self.activity_repo.update_user_activity(
                    UpdateUserActivitySchema(
                        user_id=user_id,
                        status="online",
                        connected_at=connected_at,
                    )
                )

                await self.activity_ws_manager.connect(websocket, user_activity)
                authenticated = True

            online_users = await self.activity_repo.get_all_active_users()
            await self.activity_ws_manager.send_personal_message(
                {
                    "event": "online_users",
                    "users": [user.model_dump(mode="json") for user in online_users],
                },
                user_id=user_id,
            )

            while True:
                await websocket.receive_json()
        except WebSocketDisconnect:
            pass
        except (
            asyncio.TimeoutError,
            TokenExpiredError,
            InvalidTokenError,
            json.JSONDecodeError,
            KeyError,
            ValueError,
            TypeError,
        ):
            await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
            return
        except asyncio.CancelledError:
            raise
        finally:
            if authenticated and user_id is not None:
                async with self._user_locks.setdefault(user_id, asyncio.Lock()):
                    is_last = await self.activity_ws_manager.disconnect(
                        user_id, websocket
                    )
                    if is_last:
                        await self.activity_repo.update_user_activity(
                            UpdateUserActivitySchema(
                                user_id=user_id,
                                status="offline",
                                disconnected_at=datetime.now(timezone.utc),
                            )
                        )
