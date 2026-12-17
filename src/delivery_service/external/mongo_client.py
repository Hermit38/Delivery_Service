"""Клиент MongoDB (motor): лог расчётов стоимости доставки.

Клиент создаётся один раз при старте приложения (lifespan) со встроенным
пулом соединений motor и переиспользуется всеми сервисами. Не создавать
новое подключение на каждый запрос.
"""

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger

logger = get_logger(__name__)


async def create_mongo_client() -> AsyncIOMotorClient:
    """Создать async-клиент MongoDB и проверить подключение (ping)."""
    client: AsyncIOMotorClient = AsyncIOMotorClient(
        settings.mongo_url,
        maxPoolSize=50,
        serverSelectionTimeoutMS=5000,
    )
    await client.admin.command("ping")
    logger.info("mongo_connected")
    return client


def get_mongo_database(client: AsyncIOMotorClient) -> AsyncIOMotorDatabase:
    """Получить базу логов из настроек приложения."""
    return client[settings.mongo_db]
