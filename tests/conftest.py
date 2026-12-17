"""Фикстуры интеграционных тестов.

Стратегия: тесты гоняются против реальной PostgreSQL (тот же docker-инстанс),
но в отдельной тестовой БД, чтобы не трогать данные разработки.
Приложение поднимается in-process через httpx ASGITransport + LifespanManager —
тестируется весь стек: middleware сессий, роуты, сервисы, репозитории, БД.
"""

import asyncio
from collections.abc import AsyncIterator

import asyncpg
import httpx
import pytest
from alembic import command
from alembic.config import Config
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from delivery_service.core.config import settings

TEST_DB_NAME = "delivery_service_test"

_base_url, _ = settings.database_url.rsplit("/", 1)
settings.database_url = f"{_base_url}/{TEST_DB_NAME}"

settings.cost_calculation_enabled = False

settings.parcel_worker_enabled = False

settings.rabbitmq_queue = "parcel_registration_test"

_redis_base, _ = settings.redis_url.rsplit("/", 1)
settings.redis_url = f"{_redis_base}/14"

settings.mongo_db = "delivery_logs_test"

settings.qdrant_knowledge_collection = "knowledge_base_test"


def _failing_http_client() -> httpx.AsyncClient:
    """HTTP-клиент, имитирующий недоступный ЦБ (без выхода в сеть)."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("cbr unavailable")

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def _ensure_test_database() -> None:
    """Создать тестовую БД, если её ещё нет."""
    admin_url = settings.database_url.replace("+asyncpg", "").rsplit("/", 1)[0] + "/postgres"
    conn = await asyncpg.connect(admin_url)
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB_NAME)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    finally:
        await conn.close()


@pytest.fixture(scope="session", autouse=True)
def prepare_database() -> None:
    """Создать тестовую БД и применить миграции (включая сид типов).

    Синхронная фикстура: alembic env.py внутри вызывает asyncio.run(),
    поэтому её нельзя выполнять внутри запущенного event loop.
    """
    asyncio.run(_ensure_test_database())
    config = Config("alembic.ini")
    command.upgrade(config, "head")


@pytest.fixture()
async def client() -> AsyncIterator[AsyncClient]:
    """HTTP-клиент к приложению с поднятым lifespan (пулы БД/Redis и т.д.).

    Перед каждым тестом тестовая очередь RabbitMQ очищается, а HTTP-клиент
    приложения подменяется на «недоступный ЦБ» (воркер сохраняет посылки
    без стоимости; тесты, которым нужен курс, подменяют клиент сами).
    После каждого теста таблица посылок и коллекция лога расчётов
    в MongoDB очищаются. Куки сессии живут внутри клиента — для «чужой»
    сессии в тесте делается cookies.clear().
    """
    from delivery_service.main import app
    from delivery_service.repositories.delivery_cost_log import COLLECTION_NAME

    async with LifespanManager(app):
        queue = await app.state.rabbitmq_channel.declare_queue(
            settings.rabbitmq_queue, durable=True
        )
        await queue.purge()

        await app.state.redis.flushdb()

        mock_http = _failing_http_client()
        original_http = app.state.http_client
        app.state.http_client = mock_http
        try:
            transport = ASGITransport(app=app)
            async with AsyncClient(transport=transport, base_url="http://test") as http_client:
                yield http_client
        finally:
            app.state.http_client = original_http
            await mock_http.aclose()
        async with app.state.db_session_factory() as session:
            await session.execute(text("TRUNCATE TABLE parcels"))
            await session.commit()
        await app.state.mongo_db[COLLECTION_NAME].delete_many({})


async def register_parcel(
    client: AsyncClient,
    *,
    name: str = "Тестовая посылка",
    weight: float = 1.5,
    type_id: int = 1,
    content_value_usd: float = 100.0,
) -> str:
    """Зарегистрировать посылку и вернуть её id.

    POST публикует сообщение в брокер; постоянный воркер в тестах
    отключён, поэтому очередь обрабатывается явным прогоном — к возврату
    из функции посылка гарантированно сохранена в БД (без стоимости:
    ЦБ «недоступен», см. фикстуру client).
    """
    from delivery_service.main import app
    from delivery_service.services.parcel_worker import drain_registration_queue

    response = await client.post(
        "/parcels",
        json={
            "name": name,
            "weight": weight,
            "type_id": type_id,
            "content_value_usd": content_value_usd,
        },
    )
    assert response.status_code == 201, response.text
    processed = await drain_registration_queue(app)
    assert processed == 1
    return response.json()["id"]
