"""Тесты лога расчётов в MongoDB и статистики по типам за день (Этап 8, п. 35).

Лог пишется при любом расчёте стоимости: и воркером RabbitMQ, и
периодической задачей (ручной запуск через отладочный эндпоинт).
Статистика — GET /stats/delivery-costs, агрегация в MongoDB.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from conftest import register_parcel
from httpx import AsyncClient
from test_delivery_cost import make_cbr_client

from delivery_service.repositories.delivery_cost_log import COLLECTION_NAME


async def _calculate_with_rate(client: AsyncClient, rate: float) -> None:
    """Подменить ЦБ на курс rate и запустить расчёт необработанных."""
    from delivery_service.main import app

    mock_http, _ = make_cbr_client({"Valute": {"USD": {"Value": rate}}})
    original_http = app.state.http_client
    app.state.http_client = mock_http
    try:
        await app.state.redis.flushdb()
        response = await client.post("/tasks/calculate-delivery-cost")
        assert response.status_code == 200, response.text
    finally:
        app.state.http_client = original_http
        await mock_http.aclose()


async def test_worker_calculation_logged_to_mongo(client: AsyncClient) -> None:
    """Расчёт воркером логируется в MongoDB: id посылки, тип, стоимость, дата."""
    from delivery_service.main import app

    mock_http, _ = make_cbr_client({"Valute": {"USD": {"Value": 100.0}}})
    original_http = app.state.http_client
    app.state.http_client = mock_http
    try:
        await app.state.redis.flushdb()
        parcel_id = await register_parcel(client)
    finally:
        app.state.http_client = original_http
        await mock_http.aclose()

    document = await app.state.mongo_db[COLLECTION_NAME].find_one({"parcel_id": parcel_id})
    assert document is not None
    assert document["parcel_type_id"] == 1
    assert document["parcel_type"] == "одежда"
    assert document["delivery_cost_rub"].to_decimal() == Decimal("175.00")
    assert document["calculated_at"].date() == datetime.now(UTC).date()


async def test_periodic_calculation_logged_to_mongo(client: AsyncClient) -> None:
    """Расчёт периодической задачей тоже попадает в лог MongoDB."""
    from delivery_service.main import app

    parcel_id = await register_parcel(client)
    await _calculate_with_rate(client, 100.0)

    document = await app.state.mongo_db[COLLECTION_NAME].find_one({"parcel_id": parcel_id})
    assert document is not None
    assert document["delivery_cost_rub"].to_decimal() == Decimal("175.00")


async def test_daily_stats_aggregates_costs_by_type(client: AsyncClient) -> None:
    """Суммы стоимостей по типам за день через aggregation pipeline."""
    await register_parcel(client, name="Куртка", weight=1.5, type_id=1, content_value_usd=100.0)
    await register_parcel(client, name="Шапка", weight=1.0, type_id=1, content_value_usd=50.0)
    await register_parcel(client, name="Телефон", weight=2.0, type_id=2, content_value_usd=200.0)

    await _calculate_with_rate(client, 100.0)

    today = datetime.now(UTC).date().isoformat()
    response = await client.get("/stats/delivery-costs", params={"day": today})
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["date"] == today
    items = {item["parcel_type"]: item for item in data["items"]}
    assert Decimal(str(items["одежда"]["total_cost_rub"])) == Decimal("275.00")
    assert items["одежда"]["parcels_count"] == 2
    assert Decimal(str(items["электроника"]["total_cost_rub"])) == Decimal("300.00")
    assert items["электроника"]["parcels_count"] == 1
    assert Decimal(str(data["total_cost_rub"])) == Decimal("575.00")


async def test_daily_stats_defaults_to_today_and_empty_day(client: AsyncClient) -> None:
    """Без параметра day — статистика за сегодня; за день без расчётов — пусто."""
    await register_parcel(client)
    await _calculate_with_rate(client, 100.0)

    response = await client.get("/stats/delivery-costs")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["date"] == datetime.now(UTC).date().isoformat()
    assert len(data["items"]) == 1
    assert data["items"][0]["parcel_type"] == "одежда"

    yesterday = (date.today() - timedelta(days=1)).isoformat()
    response = await client.get("/stats/delivery-costs", params={"day": yesterday})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["date"] == yesterday
    assert data["items"] == []
    assert Decimal(data["total_cost_rub"]) == Decimal("0")
