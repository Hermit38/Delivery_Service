"""Расчёт стоимости доставки посылок.

Формула из ТЗ:
    Стоимость = (вес_кг * 0.5 + стоимость_содержимого_usd * 0.01) * курс_USD_RUB

Периодическая задача и отладочный эндпоинт используют один и тот же метод
calculate_unprocessed — единая точка расчёта. Каждый расчёт логируется
в MongoDB через DeliveryCostLogService (см. services/delivery_cost_log.py).
"""

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger
from delivery_service.repositories import ParcelRepository, ParcelTypeRepository
from delivery_service.services.delivery_cost_log import DeliveryCostLogService
from delivery_service.services.exchange_rate import ExchangeRateService

logger = get_logger(__name__)

_WEIGHT_FACTOR = Decimal("0.5")
_VALUE_FACTOR = Decimal("0.01")
_KOPECKS = Decimal("0.01")


def calculate_delivery_cost(
    weight: Decimal, content_value_usd: Decimal, usd_rub_rate: Decimal
) -> Decimal:
    """Вычислить стоимость доставки в рублях (округление до копеек)."""
    cost = (weight * _WEIGHT_FACTOR + content_value_usd * _VALUE_FACTOR) * usd_rub_rate
    return cost.quantize(_KOPECKS, rounding=ROUND_HALF_UP)


class DeliveryCostService:
    """Проставление стоимости доставки необработанным посылкам."""

    def __init__(
        self,
        db: AsyncSession,
        exchange_rates: ExchangeRateService,
        cost_log: DeliveryCostLogService,
    ) -> None:
        self._db = db
        self._parcels = ParcelRepository(db)
        self._rates = exchange_rates
        self._cost_log = cost_log

    async def calculate_unprocessed(self) -> int:
        """Рассчитать стоимость для пачки необработанных посылок.

        Каждый расчёт логируется в MongoDB (id посылки, тип, стоимость,
        дата) — по этим данным строится дневная статистика по типам.

        Returns:
            Количество обработанных посылок.
        """
        rate = await self._rates.get_usd_rub()
        parcels = await self._parcels.get_unprocessed(settings.cost_calculation_batch_size)
        if not parcels:
            return 0

        # Имена типов для лога: тип в выборке не подгружается (lazyload
        # из-за FOR UPDATE SKIP LOCKED), справочник мал — берём целиком.
        type_names = {t.id: t.name for t in await ParcelTypeRepository(self._db).get_all()}

        for parcel in parcels:
            parcel.delivery_cost_rub = calculate_delivery_cost(
                parcel.weight, parcel.content_value_usd, rate
            )
        await self._parcels.commit()

        for parcel in parcels:
            await self._cost_log.log_calculation(
                parcel_id=parcel.id,
                parcel_type_id=parcel.type_id,
                parcel_type=type_names[parcel.type_id],
                cost_rub=parcel.delivery_cost_rub,
            )

        logger.info("delivery_cost_calculated", processed=len(parcels), usd_rub=str(rate))
        return len(parcels)
