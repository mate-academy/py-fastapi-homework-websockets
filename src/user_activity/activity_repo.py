from typing import List

from pymongo.asynchronous.database import AsyncDatabase

from schemas.user_activity import (
    UpdateUserActivitySchema,
    UserActivitySchema,
    UserBaseDTO,
)
from user_activity.interfaces import UserActivityRepoInterface

COLLECTION_NAME = "user_activity"


class UserActivityRepository(UserActivityRepoInterface):
    def __init__(self, db: AsyncDatabase) -> None:
        self.db = db

    @property
    def collection(self):
        return self.db[COLLECTION_NAME]

    async def create_user_activity(self, user_data: UserBaseDTO) -> None:
        await self.collection.update_one(
            {"user_id": user_data.id},
            {
                "$set": {
                    "user_id": user_data.id,
                    "email": user_data.email,
                    "status": "offline",
                    "connected_at": None,
                    "disconnected_at": None,
                }
            },
            upsert=True,
        )

    async def update_user_activity(
        self, user_data: UpdateUserActivitySchema
    ) -> UserActivitySchema:
        update_fields = user_data.model_dump(exclude_none=True)
        await self.collection.update_one(
            {"user_id": user_data.user_id},
            {"$set": update_fields},
        )

        document = await self.collection.find_one(
            {"user_id": user_data.user_id}, {"_id": 0}
        )
        if document is None:
            raise ValueError(
                f"No activity record for user {user_data.user_id}."
            )
        return UserActivitySchema(**document)

    async def get_all_active_users(self) -> List[UserActivitySchema]:
        cursor = self.collection.find({"status": "online"}, {"_id": 0})
        return [UserActivitySchema(**document) async for document in cursor]
