"""Роуты статистики по расчётам стоимости доставки (лог в MongoDB)."""

from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Query

from delivery_service.api.deps import DeliveryCostLogServiceDep
from delivery_service.schemas import DailyCostStatsResponse

router = APIRouter(prefix="/stats", tags=["stats"])


@router.get(
    "/delivery-costs",
    response_model=DailyCostStatsResponse,
    summary="Суммы стоимостей доставки по типам посылок за день",
)
async def get_daily_delivery_cost_stats(
    service: DeliveryCostLogServiceDep,
    day: Annotated[
        date | None,
        Query(description="День статистики (UTC, YYYY-MM-DD). По умолчанию — сегодня"),
    ] = None,
) -> DailyCostStatsResponse:
    """Агрегация лога расчётов в MongoDB за день.

    Каждый расчёт стоимости (воркером RabbitMQ или периодической задачей)
    логируется в MongoDB; эндпоинт группирует записи за указанный день
    по типам посылок через aggregation pipeline и возвращает сумму
    стоимостей и количество посылок по каждому типу.
    """
    if day is None:
        day = datetime.now(UTC).date()
    return await service.get_daily_stats(day)
