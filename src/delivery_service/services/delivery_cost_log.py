"""Лог расчётов стоимости доставки в MongoDB и статистика по нему.

Каждый расчёт стоимости доставки (воркером RabbitMQ или периодической
задачей) логируется в MongoDB: id посылки, тип, стоимость, дата.
По логу строится статистика — суммы стоимостей по типам за день
(aggregation pipeline, см. repositories/delivery_cost_log.py).

Лог вспомогательный: его сбой не должен ронять основной расчёт,
поэтому ошибки записи логируются и проглатываются.
"""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from bson.decimal128 import Decimal128
from motor.motor_asyncio import AsyncIOMotorDatabase

from delivery_service.core.logging import get_logger
from delivery_service.repositories.delivery_cost_log import DeliveryCostLogRepository
from delivery_service.schemas.stats import DailyCostStatsItem, DailyCostStatsResponse

logger = get_logger(__name__)


class DeliveryCostLogService:
    """Запись расчётов в лог и выборка дневной статистики по типам."""

    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self._logs = DeliveryCostLogRepository(db)

    async def log_calculation(
        self,
        *,
        parcel_id: uuid.UUID,
        parcel_type_id: int,
        parcel_type: str,
        cost_rub: Decimal,
    ) -> None:
        """Записать расчёт стоимости в лог (best-effort).

        Ошибка записи не прерывает основной поток (регистрацию/расчёт) —
        фиксируется в логах приложения.
        """
        document = {
            "parcel_id": str(parcel_id),
            "parcel_type_id": parcel_type_id,
            "parcel_type": parcel_type,
            "delivery_cost_rub": Decimal128(cost_rub),
            "calculated_at": datetime.now(UTC),
        }
        try:
            await self._logs.insert(document)
        except Exception:
            logger.exception("delivery_cost_log_failed", parcel_id=str(parcel_id))
            return
        logger.info("delivery_cost_logged", parcel_id=str(parcel_id), cost_rub=str(cost_rub))

    async def get_daily_stats(self, day: date) -> DailyCostStatsResponse:
        """Суммы стоимостей доставки по типам посылок за день (UTC)."""
        rows = await self._logs.aggregate_daily_by_type(day)
        items = [
            DailyCostStatsItem(
                parcel_type=row["_id"],
                total_cost_rub=row["total_cost_rub"].to_decimal(),
                parcels_count=row["parcels_count"],
            )
            for row in rows
        ]
        total = sum((item.total_cost_rub for item in items), Decimal("0"))
        return DailyCostStatsResponse(date=day, items=items, total_cost_rub=total)
