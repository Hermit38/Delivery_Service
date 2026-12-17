"""Точка входа приложения FastAPI.

Запуск (продакшен, из контейнера):
    gunicorn delivery_service.main:app -k uvicorn.workers.UvicornWorker

Здесь только сборка приложения — без uvicorn.run() в коде.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from delivery_service.api.routes import parcels, stats, support, tasks
from delivery_service.core.config import settings
from delivery_service.core.db import create_engine, create_session_factory
from delivery_service.core.exceptions import register_exception_handlers
from delivery_service.core.logging import get_logger, setup_logging
from delivery_service.core.sessions import SessionMiddleware
from delivery_service.external.embeddings import FastEmbedEmbedding, create_text_embedding
from delivery_service.external.http_client import create_http_client
from delivery_service.external.llm_client import create_llm
from delivery_service.external.mongo_client import create_mongo_client, get_mongo_database
from delivery_service.external.qdrant_client import create_qdrant_client
from delivery_service.external.rabbitmq import (
    create_rabbitmq_connection,
    declare_registration_queue,
)
from delivery_service.external.redis_client import create_redis_client
from delivery_service.schemas import HealthResponse
from delivery_service.services.parcel_worker import start_parcel_worker, stop_parcel_worker
from delivery_service.services.periodic import start_periodic_tasks, stop_periodic_tasks

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Инициализация ресурсов при старте и их освобождение при остановке.

    Все подключения создаются один раз с пулами и кладутся в app.state,
    эндпоинты получают их через Depends (см. api/deps.py).
    """
    setup_logging(settings.log_level, json_format=not settings.debug)

    engine = create_engine()
    app.state.db_session_factory = create_session_factory(engine)
    app.state.redis = create_redis_client()
    app.state.http_client = create_http_client()
    app.state.qdrant = create_qdrant_client()

    # RAG: локальная модель эмбеддингов (загрузка ONNX блокирующая — в потоке)
    # и LLM-клиент (None, если LLM_API_KEY не задан). Фоновому воркеру RAG
    # не нужен — там отключено настройкой rag_support_enabled.
    if settings.rag_support_enabled:
        embedding = await asyncio.to_thread(create_text_embedding)
        app.state.embedding_model = FastEmbedEmbedding(embedding)
        app.state.llm = create_llm(app.state.http_client)
    else:
        app.state.embedding_model = None
        app.state.llm = None

    # MongoDB: лог расчётов стоимости доставки (клиент с пулом motor).
    app.state.mongo = await create_mongo_client()
    app.state.mongo_db = get_mongo_database(app.state.mongo)

    # RabbitMQ: одно robust-подключение и канал на всё приложение.
    # Канал раздаётся publisher'у в эндпоинтах; воркер поднимает
    # собственный канал на этом же подключении.
    app.state.rabbitmq_connection = await create_rabbitmq_connection()
    app.state.rabbitmq_channel = await app.state.rabbitmq_connection.channel()
    await declare_registration_queue(app.state.rabbitmq_channel)

    logger.info("app_started", debug=settings.debug)
    periodic_task = start_periodic_tasks(app)
    worker_task = start_parcel_worker(app)
    yield

    await stop_parcel_worker(worker_task)
    await stop_periodic_tasks(periodic_task)
    await app.state.rabbitmq_channel.close()
    await app.state.rabbitmq_connection.close()
    app.state.mongo.close()
    await app.state.qdrant.close()
    await app.state.http_client.aclose()
    await app.state.redis.aclose()
    await engine.dispose()
    logger.info("app_stopped")


app = FastAPI(
    title="Delivery Service",
    description="Микросервис службы международной доставки",
    version="0.1.0",
    lifespan=lifespan,
)

register_exception_handlers(app)
app.add_middleware(SessionMiddleware)

app.include_router(parcels.router)
app.include_router(tasks.router)
app.include_router(stats.router)
app.include_router(support.router)

# Веб-интерфейс (плюс из ТЗ): статика внутри пакета, работает на том же
# origin — session-cookie middleware подхватывается браузером сам.
_STATIC_DIR = Path(__file__).parent / "web" / "static"
app.mount("/web", StaticFiles(directory=_STATIC_DIR, html=True), name="web")


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    """Корень перенаправляет на веб-интерфейс."""
    return RedirectResponse("/web/")


@app.get("/health", response_model=HealthResponse, tags=["service"])
async def health() -> HealthResponse:
    """Проверка живости сервиса (используется healthcheck'ом в docker-compose)."""
    return HealthResponse(status="ok")
