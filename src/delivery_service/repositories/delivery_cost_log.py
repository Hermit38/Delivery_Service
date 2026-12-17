"""Репозиторий лога расчётов стоимости в MongoDB: только запросы, без бизнес-логики."""

from datetime import date, datetime, time, timedelta
from typing import Any

from motor.motor_asyncio import AsyncIOMotorCollection, AsyncIOMotorDatabase

COLLECTION_NAME = "delivery_cost_calculations"


class DeliveryCostLogRepository:
    """Запись расчётов стоимости и агрегации по ним (MongoDB)."""

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self._collection: AsyncIOMotorCollection = db[COLLECTION_NAME]

    async def insert(self, document: dict[str, Any]) -> None:
        """Сохранить одну запись лога расчёта."""
        await self._collection.insert_one(document)

    async def aggregate_daily_by_type(self, day: date) -> list[dict[str, Any]]:
        """Суммы стоимостей по типам посылок за указанный день (UTC).

        Aggregation pipeline: фильтр по диапазону дня, группировка
        по типу посылки с суммой стоимостей и счётчиком посылок.
        """
        day_start = datetime.combine(day, time.min)
        next_day_start = day_start + timedelta(days=1)
        pipeline = [
            {"$match": {"calculated_at": {"$gte": day_start, "$lt": next_day_start}}},
            {
                "$group": {
                    "_id": "$parcel_type",
                    "total_cost_rub": {"$sum": "$delivery_cost_rub"},
                    "parcels_count": {"$sum": 1},
                }
            },
            {"$sort": {"_id": 1}},
        ]
        return await self._collection.aggregate(pipeline).to_list(length=None)
