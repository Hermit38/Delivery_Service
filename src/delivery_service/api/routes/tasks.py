"""Служебные роуты: ручной запуск периодических задач (для отладки)."""

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from delivery_service.services.periodic import run_calculation_once

router = APIRouter(prefix="/tasks", tags=["tasks"])


class CalculationRunResponse(BaseModel):
    """Результат ручного запуска расчёта стоимости доставки."""

    processed: int = Field(description="Количество посылок, получивших стоимость доставки")


@router.post(
    "/calculate-delivery-cost",
    response_model=CalculationRunResponse,
    summary="Запустить расчёт стоимости доставки вне расписания",
)
async def run_delivery_cost_calculation(request: Request) -> CalculationRunResponse:
    """Отладочный запуск периодической задачи расчёта стоимости.

    Выполняет тот же код, что и фоновая задача по расписанию:
    берёт пачку необработанных посылок и проставляет им стоимость
    доставки по текущему курсу USD/RUB.
    """
    processed = await run_calculation_once(request.app)
    return CalculationRunResponse(processed=processed)
