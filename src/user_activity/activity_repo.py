from typing import List

from pymongo.asynchronous.database import AsyncDatabase

from schemas.user_activity import UserBaseDTO, UpdateUserActivitySchema, UserActivitySchema
from user_activity.interfaces import UserActivityRepoInterface


class UserActivityRepository(UserActivityRepoInterface):
    """MongoDB-backend implementation of the user activity repository."""

    def __init__(self, db: AsyncDatabase) -> None:
        self.db = db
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
            self,
            user_data: UpdateUserActivitySchema
    ) -> UserActivitySchema:
        update_fields = user_data.model_dump(exclude_none=True)
        update_fields.pop("user_id", None)

        await self.collection.update_one(
            {"user_id": user_data.user_id},
            {"$set": update_fields},
            upsert=True,
        )

        document = await self.collection.find_one(
            {"user_id": user_data.user_id},
            {"_id": 0},
        )
        return UserActivitySchema(**document)

    async def get_all_active_users(self) -> List[UserActivitySchema]:
        cursor = self.collection.find({"status": "online"}, {"_id": 0})
        documents = await cursor.to_list(length=None)
        return [UserActivitySchema(**doc) for doc in documents]
