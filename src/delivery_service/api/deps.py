"""FastAPI-зависимости (Depends) для эндпоинтов.

Все ресурсы берутся из app.state, где они созданы один раз в lifespan.
Здесь только выдача уже готовых объектов — без создания подключений.
"""

import uuid
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request
from motor.motor_asyncio import AsyncIOMotorDatabase
from sqlalchemy.ext.asyncio import AsyncSession

if TYPE_CHECKING:
    from delivery_service.services import DeliveryCostLogService, ParcelService, RagService


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """Выдать сессию БД на время запроса (из фабрики пула)."""
    session_factory = request.app.state.db_session_factory
    async with session_factory() as session:
        yield session


def get_session_id(request: Request) -> uuid.UUID:
    """Получить id текущей сессии (установлен SessionMiddleware)."""
    return request.state.session_id


def get_mongo_db(request: Request) -> AsyncIOMotorDatabase:
    """Получить базу MongoDB (лог расчётов) из ресурсов приложения."""
    return request.app.state.mongo_db


DbSession = Annotated[AsyncSession, Depends(get_db)]
SessionId = Annotated[uuid.UUID, Depends(get_session_id)]
MongoDb = Annotated[AsyncIOMotorDatabase, Depends(get_mongo_db)]


def get_parcel_service(db: DbSession, request: Request) -> "ParcelService":
    """Собрать сервис посылок с репозиториями на текущей сессии БД.

    Publisher создаётся поверх канала из app.state (канал один на
    приложение, создан в lifespan — не пересоздаём подключения).
    """
    from delivery_service.external.rabbitmq import ParcelRegistrationPublisher
    from delivery_service.repositories import ParcelRepository, ParcelTypeRepository
    from delivery_service.services import ParcelService

    return ParcelService(
        ParcelRepository(db),
        ParcelTypeRepository(db),
        ParcelRegistrationPublisher(request.app.state.rabbitmq_channel),
    )


ParcelServiceDep = Annotated["ParcelService", Depends(get_parcel_service)]


def get_delivery_cost_log_service(mongo_db: MongoDb) -> "DeliveryCostLogService":
    """Собрать сервис лога расчётов поверх базы MongoDB из app.state."""
    from delivery_service.services import DeliveryCostLogService

    return DeliveryCostLogService(mongo_db)


DeliveryCostLogServiceDep = Annotated[
    "DeliveryCostLogService", Depends(get_delivery_cost_log_service)
]


def get_rag_service(request: Request) -> "RagService":
    """Собрать RAG-сервис из ресурсов app.state (созданы один раз в lifespan).

    Все тяжёлые ресурсы (клиент Qdrant, модель эмбеддингов, LLM) уже лежат
    в app.state — здесь только лёгкая сборка сервиса без новых подключений.
    """
    from delivery_service.services.rag import RagService

    return RagService(
        qdrant=request.app.state.qdrant,
        embed_model=request.app.state.embedding_model,
        llm=request.app.state.llm,
    )


RagServiceDep = Annotated["RagService", Depends(get_rag_service)]
