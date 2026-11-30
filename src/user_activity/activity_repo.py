from datetime import timezone
from typing import List

from bson.codec_options import CodecOptions
from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase

from schemas.user_activity import UserBaseDTO, UpdateUserActivitySchema, UserActivitySchema
from user_activity.interfaces import UserActivityRepoInterface


class UserActivityRepository(UserActivityRepoInterface):
    """MongoDB-backend implementation of the user activity repository."""

    def __init__(self, db: AsyncDatabase) -> None:
        """
        Initialize the repository with a MongoDB database instance.

        Args:
            db (AsyncDatabase): The async PyMongo database instance.
        """
        self.collection = db.get_collection(
            "user_activity",
            codec_options=CodecOptions(tz_aware=True, tzinfo=timezone.utc),
        )

    async def create_user_activity(self, user_data: UserBaseDTO) -> None:
        """
        Create or reset a user's activity record with an initial "offline" status.

        Args:
            user_data (UserBaseDTO): Basic user data (id and email) to seed the activity record.

        Returns:
            None
        """
        await self.collection.create_index("user_id", unique=True)
        await self.collection.update_one(
            {"user_id": user_data.id},
            {"$set": {
                "email": user_data.email,
                "status": "offline",
                "connected_at": None,
                "disconnected_at": None,
            }},
            upsert=True,
        )

    async def update_user_activity(
            self,
            user_data: UpdateUserActivitySchema
    ) -> UserActivitySchema:
        """
        Update the user's activity record created at login and return the updated document.

        Args:
            user_data (UpdateUserActivitySchema): Fields to update on the user's activity record.

        Returns:
            UserActivitySchema: The updated activity record.
        """
        document = await self.collection.find_one_and_update(
            {"user_id": user_data.user_id},
            {"$set": user_data.model_dump(exclude={"user_id"}, exclude_none=True)},
            projection={"_id": 0},
            return_document=ReturnDocument.AFTER,
        )
        if document is None:
            raise LookupError(f"No activity record for user {user_data.user_id}")

        return UserActivitySchema.model_validate(document)

    async def get_all_active_users(self) -> List[UserActivitySchema]:
        """
        Retrieve all users that currently have an "online" status.

        Returns:
            List[UserActivitySchema]: A list of activity records for all online users.
        """
        cursor = self.collection.find({"status": "online"}, {"_id": 0})
        return [UserActivitySchema.model_validate(document) async for document in cursor]
