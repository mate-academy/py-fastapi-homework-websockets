from datetime import datetime, timezone
from typing import List

from motor.motor_asyncio import AsyncIOMotorDatabase

from schemas.user_activity import (
    UpdateUserActivitySchema,
    UserActivitySchema,
    UserBaseDTO,
)
from user_activity.interfaces import UserActivityRepoInterface


class UserActivityRepository(UserActivityRepoInterface):
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.collection = db["user_activity"]

    async def create_user_activity(self, user_data: UserBaseDTO) -> None:
        await self.collection.update_one(
            {"user_id": user_data.id},
            {
                "$set": {
                    "user_id": user_data.id,
                    "email": user_data.email,
                    "status": "offline",
                }
            },
            upsert=True,
        )

    async def update_user_activity(
        self, user_data: UpdateUserActivitySchema
    ) -> UserActivitySchema:
        update_fields: dict = {}
        payload = user_data.model_dump(exclude_unset=True)
        for field, value in payload.items():
            if field != "user_id" and value is not None:
                update_fields[field] = value

        if update_fields:
            await self.collection.update_one(
                {"user_id": user_data.user_id},
                {"$set": update_fields},
                upsert=True,
            )

        doc = await self.collection.find_one(
            {"user_id": user_data.user_id},
            {"_id": 0},
        )
        if doc is None:
            doc = {
                "user_id": user_data.user_id,
                "email": getattr(user_data, "email", ""),
                "status": user_data.status or "offline",
                "connected_at": user_data.connected_at,
                "disconnected_at": user_data.disconnected_at,
            }
        return UserActivitySchema(**doc)

    async def get_all_active_users(self) -> List[UserActivitySchema]:
        cursor = self.collection.find({"status": "online"}, {"_id": 0})
        docs = await cursor.to_list(length=None)
        return [UserActivitySchema(**doc) for doc in docs]
