from typing import List

from pymongo.asynchronous.database import AsyncDatabase

from exceptions import UserActivityNotFoundError
from schemas.user_activity import UserBaseDTO, UpdateUserActivitySchema, UserActivitySchema
from user_activity.interfaces import UserActivityRepoInterface


class UserActivityRepository(UserActivityRepoInterface):
    """MongoDB-backend implementation of the user activity repository."""

    def __init__(self, db: AsyncDatabase) -> None:
        """Initialize the repository with a MongoDB database instance."""
        self.db = db

    async def create_user_activity(self, user_data: UserBaseDTO) -> None:
        """Create or reset a user's activity record with an "offline" status."""
        await self.db["user_activity"].update_one(
            {"user_id": user_data.id},
            {"$set": {"email": user_data.email, "status": "offline"}},
            upsert=True
        )

    async def update_user_activity(
            self,
            user_data: UpdateUserActivitySchema
    ) -> UserActivitySchema:
        """
        Update a user's activity record and return the resulting document.

        Raises:
            UserActivityNotFoundError: If the user has no activity record.
        """
        query = {"user_id": user_data.user_id}
        await self.db["user_activity"].update_one(
            query,
            {"$set": user_data.model_dump(exclude_none=True)}
        )
        document = await self.db["user_activity"].find_one(query, {"_id": 0})
        if document is None:
            raise UserActivityNotFoundError(f"No activity record for user {user_data.user_id}.")
        return UserActivitySchema(**document)

    async def get_all_active_users(self) -> List[UserActivitySchema]:
        """Return the activity records of all online users."""
        cursor = self.db["user_activity"].find({"status": "online"}, {"_id": 0})
        return [UserActivitySchema(**document) async for document in cursor]
