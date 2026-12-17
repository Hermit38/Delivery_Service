"""Клиент API Центробанка РФ: курс доллара к рублю.

Источник: https://www.cbr-xml-daily.ru/daily_json.js
HTTP-клиент передаётся извне (создан один раз в lifespan с пулом соединений).
"""

from decimal import Decimal

import httpx

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger

logger = get_logger(__name__)


class CbrApiError(Exception):
    """Ошибка получения или разбора курса ЦБ."""


class CbrClient:
    """Получение курса USD/RUB с сайта ЦБ."""

    def __init__(self, http_client: httpx.AsyncClient) -> None:
        self._http = http_client

    async def fetch_usd_rub(self) -> Decimal:
        """Запросить текущий курс USD/RUB.

        Raises:
            CbrApiError: при сетевой ошибке или неожиданном формате ответа.
        """
        try:
            response = await self._http.get(settings.cbr_url)
            response.raise_for_status()
            value = response.json()["Valute"]["USD"]["Value"]
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            logger.warning("cbr_fetch_failed", error=str(exc))
            raise CbrApiError(f"Не удалось получить курс ЦБ: {exc}") from exc

        rate = Decimal(str(value))
        logger.info("cbr_rate_fetched", usd_rub=str(rate))
        return rate
