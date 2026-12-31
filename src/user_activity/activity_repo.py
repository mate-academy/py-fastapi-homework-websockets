from typing import Any, Dict, List

from pymongo.asynchronous.database import AsyncDatabase

from schemas.user_activity import (
    UserBaseDTO,
    UpdateUserActivitySchema,
    UserActivitySchema,
)
from user_activity.interfaces import UserActivityRepoInterface


class UserActivityRepository(UserActivityRepoInterface):
    """MongoDB-backend implementation of the user activity repository."""

    COLLECTION_NAME = "user_activity"

    def __init__(self, db: AsyncDatabase) -> None:
        """
        Initialize the repository with a MongoDB database instance.

        Args:
            db (AsyncDatabase): The Motor async MongoDB database instance.
        """
        self.db = db
        self.collection = self.db[self.COLLECTION_NAME]

    async def create_user_activity(self, user_data: UserBaseDTO) -> None:
        """
        Create or reset a user's activity record with an initial "offline" status.

        Args:
            user_data (UserBaseDTO): Basic user data (id and email) to seed the activity record.

        Returns:
            None
        """
        await self.collection.update_one(
            {"user_id": user_data.id},
            {
                "$set": {
                    "email": user_data.email,
                    "status": "offline",
                },
                "$setOnInsert": {
                    "user_id": user_data.id,
                },
                "$unset": {
                    "connected_at": "",
                    "disconnected_at": "",
                },
            },
            upsert=True,
        )

    async def update_user_activity(
            self,
            user_data: UpdateUserActivitySchema
    ) -> UserActivitySchema:
        """
        Update (or create) a user's activity record and return the resulting document.

        Args:
            user_data (UpdateUserActivitySchema): Fields to update on the user's activity record.

        Returns:
            UserActivitySchema: The updated activity record.
        """
        set_fields: Dict[str, Any] = {"status": user_data.status}
        unset_fields: Dict[str, str] = {}

        if user_data.status == "offline":
            unset_fields["connected_at"] = ""
            unset_fields["disconnected_at"] = ""
        else:
            if user_data.connected_at is not None:
                set_fields["connected_at"] = user_data.connected_at
            if user_data.disconnected_at is not None:
                set_fields["disconnected_at"] = user_data.disconnected_at
            else:
                unset_fields["disconnected_at"] = ""

        update_doc: Dict[str, Any] = {
            "$set": set_fields,
            "$setOnInsert": {"user_id": user_data.user_id},
        }
        if unset_fields:
            update_doc["$unset"] = unset_fields

        await self.collection.update_one(
            {"user_id": user_data.user_id},
            update_doc,
            upsert=True,
        )

        document = await self.collection.find_one(
            {"user_id": user_data.user_id},
            {"_id": 0},
        )
        return UserActivitySchema.model_validate(document)

    async def get_all_active_users(self) -> List[UserActivitySchema]:
        """
        Retrieve all users that currently have an "online" status.

        Returns:
            List[UserActivitySchema]: A list of activity records for all online users.
        """
        cursor = self.collection.find({"status": "online"}, {"_id": 0})
        documents = await cursor.to_list(length=None)
        return [UserActivitySchema.model_validate(doc) for doc in documents]
