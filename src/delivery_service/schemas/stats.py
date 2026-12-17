"""Pydantic-схемы ответов статистики по расчётам стоимости доставки."""

from datetime import date as dt_date  # алиас: поле `date` не должно перекрывать тип
from decimal import Decimal

from pydantic import BaseModel, Field


class DailyCostStatsItem(BaseModel):
    """Агрегат по одному типу посылок за день."""

    parcel_type: str = Field(description="Название типа посылки")
    total_cost_rub: Decimal = Field(description="Сумма стоимостей доставки в рублях")
    parcels_count: int = Field(description="Количество рассчитанных посылок")


class DailyCostStatsResponse(BaseModel):
    """Статистика расчётов стоимости доставки за день (по типам посылок)."""

    date: dt_date = Field(description="День, за который собрана статистика (UTC)")
    items: list[DailyCostStatsItem]
    total_cost_rub: Decimal = Field(description="Сумма стоимостей по всем типам за день")
