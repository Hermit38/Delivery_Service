"""Тесты воркера регистрации посылок из RabbitMQ (Этап 8, п. 34).

Постоянный воркер в тестах отключён (conftest), очередь обрабатывается
явным прогоном drain_registration_queue — тот же код, что у воркера.
"""

import aio_pika
from conftest import register_parcel
from httpx import AsyncClient
from test_delivery_cost import make_cbr_client

from delivery_service.core.config import settings

PARCEL_PAYLOAD = {
    "name": "Куртка зимняя",
    "weight": 1.5,
    "type_id": 1,
    "content_value_usd": 100.0,
}


async def test_registration_publishes_to_broker_not_db(client: AsyncClient) -> None:
    """POST /parcels не пишет в БД напрямую: посылка появляется
    только после обработки сообщения воркером."""
    from delivery_service.main import app
    from delivery_service.services.parcel_worker import drain_registration_queue

    response = await client.post("/parcels", json=PARCEL_PAYLOAD)
    assert response.status_code == 201
    parcel_id = response.json()["id"]

    # До обработки воркером посылки нет в БД
    assert (await client.get(f"/parcels/{parcel_id}")).status_code == 404

    assert await drain_registration_queue(app) == 1
    assert (await client.get(f"/parcels/{parcel_id}")).status_code == 200


async def test_worker_saves_and_calculates_delivery_cost(client: AsyncClient) -> None:
    """Воркер сохраняет посылку и сразу рассчитывает стоимость по курсу."""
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

    parcel = (await client.get(f"/parcels/{parcel_id}")).json()
    # (1.5*0.5 + 100*0.01) * 100 = 175.00
    assert parcel["delivery_cost"] == "175.00"


async def test_worker_defers_cost_periodic_fallback(client: AsyncClient) -> None:
    """Курс недоступен: воркер сохраняет без стоимости, периодическая
    задача (fallback) догоняет посылку позже."""
    from delivery_service.main import app

    # ЦБ «недоступен» (мок по умолчанию в фикстуре client)
    parcel_id = await register_parcel(client)
    parcel = (await client.get(f"/parcels/{parcel_id}")).json()
    assert parcel["delivery_cost"] == "Не рассчитано"

    # Fallback: ручной запуск периодической задачи с рабочим курсом
    mock_http, _ = make_cbr_client({"Valute": {"USD": {"Value": 100.0}}})
    original_http = app.state.http_client
    app.state.http_client = mock_http
    try:
        await app.state.redis.flushdb()
        response = await client.post("/tasks/calculate-delivery-cost")
        assert response.json() == {"processed": 1}
    finally:
        app.state.http_client = original_http
        await mock_http.aclose()

    parcel = (await client.get(f"/parcels/{parcel_id}")).json()
    assert parcel["delivery_cost"] == "175.00"


async def test_invalid_message_dropped_without_requeue(client: AsyncClient) -> None:
    """Битое сообщение отвергается без requeue и не блокирует очередь."""
    from delivery_service.main import app
    from delivery_service.services.parcel_worker import drain_registration_queue

    await app.state.rabbitmq_channel.default_exchange.publish(
        aio_pika.Message(body=b"not a valid message"),
        routing_key=settings.rabbitmq_queue,
    )
    # Обрабатывается (reject без requeue) и не зацикливает очередь
    assert await drain_registration_queue(app) == 1
    assert await drain_registration_queue(app) == 0

    # Очередь осталась рабочей: обычная регистрация проходит
    parcel_id = await register_parcel(client)
    assert (await client.get(f"/parcels/{parcel_id}")).status_code == 200
