"""Клиент RabbitMQ (aio-pika): подключение и publisher регистрации посылок.

Подключение и канал создаются один раз при старте приложения (lifespan)
и переиспользуются всеми эндпоинтами и воркером. Robust-варианты
автоматически переподключаются при обрыве соединения с брокером.
"""

import aio_pika
from aio_pika import DeliveryMode, Message
from aio_pika.abc import AbstractRobustChannel, AbstractRobustConnection

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger
from delivery_service.schemas import ParcelRegistrationMessage

logger = get_logger(__name__)


async def create_rabbitmq_connection() -> AbstractRobustConnection:
    """Создать robust-подключение к RabbitMQ (автореконнект при обрыве)."""
    connection = await aio_pika.connect_robust(settings.rabbitmq_url)
    logger.info("rabbitmq_connected")
    return connection


async def declare_registration_queue(channel: AbstractRobustChannel) -> None:
    """Объявить очередь регистрации (идемпотентно, durable).

    Очередь объявляется и publisher'ом, и воркером с одинаковыми
    аргументами — повторное объявление безопасно.
    """
    await channel.declare_queue(settings.rabbitmq_queue, durable=True)


class ParcelRegistrationPublisher:
    """Публикация сообщений регистрации посылок в очередь RabbitMQ."""

    def __init__(self, channel: AbstractRobustChannel) -> None:
        self._channel = channel

    async def publish(self, message: ParcelRegistrationMessage) -> None:
        """Отправить сообщение в очередь регистрации (persistent)."""
        await self._channel.default_exchange.publish(
            Message(
                body=message.model_dump_json().encode(),
                delivery_mode=DeliveryMode.PERSISTENT,
                content_type="application/json",
            ),
            routing_key=settings.rabbitmq_queue,
        )
        logger.info(
            "parcel_registration_published",
            parcel_id=str(message.id),
            session_id=str(message.session_id),
        )
