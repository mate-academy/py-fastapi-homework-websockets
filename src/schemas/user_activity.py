import json
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, EmailStr, ConfigDict


class UserBaseDTO(BaseModel):
    id: int
    email: EmailStr

    model_config = ConfigDict(from_attributes=True)


class UpdateUserActivitySchema(BaseModel):
    user_id: int
    status: str
    connected_at: Optional[datetime] = None
    disconnected_at: Optional[datetime] = None


class UserActivitySchema(UpdateUserActivitySchema):
    email: EmailStr


class AuthHandShake(BaseModel):
    token: str


class UserConnectedEventSchema(BaseModel):
    event: str = "user_connected"
    user: UserActivitySchema


class UserDisconnectedEventSchema(BaseModel):
    event: str = "user_disconnected"
    user_id: int


class OnlineUsersEventSchema(BaseModel):
    event: str = "online_users"
    users: list[UserActivitySchema]
