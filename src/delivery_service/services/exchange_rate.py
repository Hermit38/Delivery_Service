"""Сервис курса валют: кэширование курса USD/RUB в Redis.

Логика:
1. Свежее значение из кэша (TTL exchange_rate_ttl_seconds) — отдаём сразу.
2. Промах кэша — запрос к ЦБ, кладём в кэш и в резервную «вечную» копию.
3. ЦБ недоступен — отдаём резервную копию (устаревший курс лучше, чем сбой).
4. Нет ни кэша, ни резерва — ExchangeRateUnavailableError.

Сбой Redis не роняет расчёт: ошибка чтения трактуется как промах кэша
(идём напрямую в ЦБ), ошибка записи только логируется.
"""

from decimal import Decimal

from fastapi import FastAPI
from redis.asyncio import Redis
from redis.exceptions import RedisError

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger
from delivery_service.external.cbr import CbrApiError, CbrClient

logger = get_logger(__name__)

CACHE_KEY = "exchange_rate:usd_rub"
STALE_KEY = "exchange_rate:usd_rub:stale"


class ExchangeRateUnavailableError(Exception):
    """Курс недоступен: ЦБ не отвечает и кэш пуст."""


class ExchangeRateService:
    """Курс USD/RUB с кэшем в Redis и резервной копией."""

    def __init__(self, redis: Redis, cbr_client: CbrClient) -> None:
        self._redis = redis
        self._cbr = cbr_client

    async def _get_cached(self, key: str) -> str | None:
        """Прочитать курс из кэша; сбой Redis трактуется как промах кэша."""
        try:
            return await self._redis.get(key)
        except RedisError:
            logger.warning("exchange_rate_cache_read_failed", key=key)
            return None

    async def get_usd_rub(self) -> Decimal:
        """Получить актуальный курс USD/RUB (кэш → ЦБ → резервная копия)."""
        cached = await self._get_cached(CACHE_KEY)
        if cached is not None:
            logger.info("exchange_rate_from_cache", usd_rub=cached)
            return Decimal(cached)

        try:
            rate = await self._cbr.fetch_usd_rub()
        except CbrApiError:
            stale = await self._get_cached(STALE_KEY)
            if stale is not None:
                logger.warning("exchange_rate_stale_fallback", usd_rub=stale)
                return Decimal(stale)
            raise ExchangeRateUnavailableError(
                "Курс ЦБ недоступен и резервная копия отсутствует"
            ) from None

        try:
            await self._redis.set(CACHE_KEY, str(rate), ex=settings.exchange_rate_ttl_seconds)
            await self._redis.set(STALE_KEY, str(rate))  # резерв без TTL
        except RedisError:  # сбой записи в кэш не должен ронять расчёт — курс уже получен
            logger.warning("exchange_rate_cache_store_failed", usd_rub=str(rate))
        return rate


def build_exchange_rate_service(app: FastAPI) -> ExchangeRateService:
    """Собрать сервис курса из ресурсов приложения (app.state)."""
    return ExchangeRateService(redis=app.state.redis, cbr_client=CbrClient(app.state.http_client))
