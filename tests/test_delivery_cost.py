"""Тесты расчёта стоимости доставки: формула, курс ЦБ с кэшем, задача."""

from decimal import Decimal

import httpx
import pytest
from conftest import register_parcel
from httpx import AsyncClient
from redis.asyncio import Redis
from redis.exceptions import RedisError

from delivery_service.core.config import settings
from delivery_service.external.cbr import CbrClient
from delivery_service.services import (
    DeliveryCostLogService,
    DeliveryCostService,
    ExchangeRateService,
    ExchangeRateUnavailableError,
    calculate_delivery_cost,
)
from delivery_service.services.exchange_rate import CACHE_KEY, STALE_KEY

CBR_JSON = {"Valute": {"USD": {"Value": 95.5, "Nominal": 1}}}


def make_cbr_client(payload: dict | Exception) -> tuple[httpx.AsyncClient, list[httpx.Request]]:
    """HTTP-клиент с подменённым транспортом: отдаёт JSON ЦБ или падает."""
    hits: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hits.append(request)
        if isinstance(payload, Exception):
            raise payload
        return httpx.Response(200, json=payload)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler)), hits


@pytest.fixture()
async def redis() -> Redis:
    """Изолированный Redis (db 15) для тестов кэша курса."""
    base, _ = settings.redis_url.rsplit("/", 1)
    client = Redis.from_url(f"{base}/15", decode_responses=True)
    await client.flushdb()
    yield client
    await client.aclose()


# --- Формула ---


def test_calculate_delivery_cost_formula() -> None:
    """(вес * 0.5 + стоимость_$ * 0.01) * курс, округление до копеек."""
    cost = calculate_delivery_cost(
        weight=Decimal("1.5"), content_value_usd=Decimal("120.50"), usd_rub_rate=Decimal("100")
    )
    # (1.5 * 0.5 + 120.50 * 0.01) * 100 = (0.75 + 1.205) * 100 = 195.50
    assert cost == Decimal("195.50")


def test_calculate_delivery_cost_rounding() -> None:
    """Округление до копеек по ROUND_HALF_UP."""
    cost = calculate_delivery_cost(
        weight=Decimal("0.001"), content_value_usd=Decimal("0"), usd_rub_rate=Decimal("90.33")
    )
    # 0.0005 * 90.33 = 0.045165 -> 0.05
    assert cost == Decimal("0.05")


# --- Курс ЦБ с кэшем ---


async def test_exchange_rate_cached_after_first_fetch(redis: Redis) -> None:
    """Первый запрос идёт в ЦБ, повторный — берётся из кэша Redis."""

    http_client, hits = make_cbr_client(CBR_JSON)
    service = ExchangeRateService(redis=redis, cbr_client=CbrClient(http_client))

    rate1 = await service.get_usd_rub()
    assert rate1 == Decimal("95.5")
    assert len(hits) == 1

    rate2 = await service.get_usd_rub()
    assert rate2 == Decimal("95.5")
    assert len(hits) == 1  # повторного обращения к ЦБ не было
    assert await redis.get(CACHE_KEY) == "95.5"
    assert await redis.get(STALE_KEY) == "95.5"

    await http_client.aclose()


async def test_exchange_rate_stale_fallback_when_cbr_down(redis: Redis) -> None:
    """При недоступном ЦБ отдаётся резервная копия курса."""

    await redis.set(STALE_KEY, "91.25")
    http_client, _ = make_cbr_client(httpx.ConnectError("cbr is down"))
    service = ExchangeRateService(redis=redis, cbr_client=CbrClient(http_client))

    rate = await service.get_usd_rub()
    assert rate == Decimal("91.25")

    await http_client.aclose()


async def test_exchange_rate_unavailable_without_cache(redis: Redis) -> None:
    """ЦБ недоступен и кэш пуст → ExchangeRateUnavailableError."""

    http_client, _ = make_cbr_client(httpx.ConnectError("cbr is down"))
    service = ExchangeRateService(redis=redis, cbr_client=CbrClient(http_client))

    with pytest.raises(ExchangeRateUnavailableError):
        await service.get_usd_rub()

    await http_client.aclose()


class _FailingWriteRedis:
    """Заглушка Redis: чтение — промах кэша, запись падает с RedisError."""

    async def get(self, key: str) -> None:
        return None

    async def set(self, *args: object, **kwargs: object) -> None:
        raise RedisError("redis is down")


async def test_exchange_rate_cache_write_failure_does_not_break() -> None:
    """Сбой записи в кэш Redis не роняет расчёт: курс возвращается без кэширования."""

    http_client, hits = make_cbr_client(CBR_JSON)
    service = ExchangeRateService(
        redis=_FailingWriteRedis(),  # type: ignore[arg-type]
        cbr_client=CbrClient(http_client),
    )

    rate = await service.get_usd_rub()
    assert rate == Decimal("95.5")
    assert len(hits) == 1

    await http_client.aclose()


class _DownRedis:
    """Заглушка полностью лежачего Redis: любые операции падают с RedisError."""

    async def get(self, key: str) -> None:
        raise RedisError("redis is down")

    async def set(self, *args: object, **kwargs: object) -> None:
        raise RedisError("redis is down")


async def test_exchange_rate_works_when_redis_down() -> None:
    """Redis лёг — чтение трактуется как промах кэша, курс берётся напрямую из ЦБ."""

    http_client, hits = make_cbr_client(CBR_JSON)
    service = ExchangeRateService(
        redis=_DownRedis(),  # type: ignore[arg-type]
        cbr_client=CbrClient(http_client),
    )

    rate = await service.get_usd_rub()
    assert rate == Decimal("95.5")
    assert len(hits) == 1

    await http_client.aclose()


async def test_exchange_rate_unavailable_when_redis_and_cbr_down() -> None:
    """Лежат и Redis, и ЦБ → ExchangeRateUnavailableError."""

    http_client, _ = make_cbr_client(httpx.ConnectError("cbr is down"))
    service = ExchangeRateService(
        redis=_DownRedis(),  # type: ignore[arg-type]
        cbr_client=CbrClient(http_client),
    )

    with pytest.raises(ExchangeRateUnavailableError):
        await service.get_usd_rub()

    await http_client.aclose()


# --- Расчёт для посылок (интеграционный, через API + отладочный эндпоинт) ---


async def test_calculate_unprocessed_via_debug_endpoint(client: AsyncClient) -> None:
    """Ручной запуск задачи проставляет стоимость всем необработанным."""
    from delivery_service.main import app

    parcel_id = await register_parcel(client)  # вес 1.5, стоимость 100

    # Подменяем HTTP-клиент приложения на мок ЦБ с курсом 100
    mock_http, _ = make_cbr_client({"Valute": {"USD": {"Value": 100.0}}})
    original_http = app.state.http_client
    app.state.http_client = mock_http
    try:
        await app.state.redis.flushdb()  # чистим кэш курса (тестовый db-индекс)

        response = await client.post("/tasks/calculate-delivery-cost")
        assert response.status_code == 200
        assert response.json() == {"processed": 1}

        # Повторный запуск — необработанных больше нет
        response = await client.post("/tasks/calculate-delivery-cost")
        assert response.json() == {"processed": 0}
    finally:
        app.state.http_client = original_http
        await mock_http.aclose()

    # Стоимость посчитана по формуле: (1.5*0.5 + 100*0.01) * 100 = 175.00
    parcel = (await client.get(f"/parcels/{parcel_id}")).json()
    assert parcel["delivery_cost"] == "175.00"

    # Фильтр по факту расчёта теперь находит посылку
    data = (await client.get("/parcels", params={"has_delivery_cost": "true"})).json()
    assert data["total"] == 1


async def test_delivery_cost_service_counts_only_unprocessed(client: AsyncClient) -> None:
    """Сервис обрабатывает только посылки без стоимости."""
    from delivery_service.main import app

    await register_parcel(client)
    await register_parcel(client)

    mock_http, _ = make_cbr_client(CBR_JSON)
    try:
        async with app.state.db_session_factory() as session:
            service = DeliveryCostService(
                db=session,
                exchange_rates=ExchangeRateService(
                    redis=app.state.redis, cbr_client=CbrClient(mock_http)
                ),
                cost_log=DeliveryCostLogService(app.state.mongo_db),
            )
            await app.state.redis.flushdb()
            processed = await service.calculate_unprocessed()
        assert processed == 2
    finally:
        await mock_http.aclose()

    # (1.5*0.5 + 100*0.01) * 95.5 = 1.75 * 95.5 = 167.125 -> 167.13
    data = (await client.get("/parcels")).json()
    assert all(item["delivery_cost"] == "167.13" for item in data["items"])
