"""Воркер регистрации посылок из очереди RabbitMQ.

Роут POST /parcels не пишет в БД напрямую, а публикует сообщение в
брокер. Воркер забирает сообщения, сохраняет посылку (с id из сообщения)
и сразу рассчитывает стоимость доставки по текущему курсу USD/RUB.

Если курс недоступен — посылка сохраняется без стоимости: периодическая
задача расчёта (см. services/periodic.py) выступает fallback'ом и
догонит такие посылки позже.

Потребление идёт постоянным asyncio-task'ом в lifespan процесса worker
(отдельный контейнер, см. worker_main.py). В api-воркерах gunicorn'а воркер
отключён (PARCEL_WORKER_ENABLED=false), чтобы задачи не дублировались.
"""

import asyncio

from aio_pika.abc import AbstractIncomingMessage
from fastapi import FastAPI
from pydantic import ValidationError

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger
from delivery_service.repositories import ParcelRepository, ParcelTypeRepository
from delivery_service.schemas import ParcelRegistrationMessage
from delivery_service.services.delivery_cost import calculate_delivery_cost
from delivery_service.services.delivery_cost_log import DeliveryCostLogService
from delivery_service.services.exchange_rate import (
    ExchangeRateUnavailableError,
    build_exchange_rate_service,
)

logger = get_logger(__name__)


async def process_registration(app: FastAPI, message: ParcelRegistrationMessage) -> None:
    """Сохранить посылку из сообщения брокера и рассчитать стоимость."""
    async with app.state.db_session_factory() as session:
        repo = ParcelRepository(session)
        parcel = await repo.create(
            id=message.id,
            session_id=message.session_id,
            name=message.name,
            weight=message.weight,
            type_id=message.type_id,
            content_value_usd=message.content_value_usd,
        )

        try:
            rate = await build_exchange_rate_service(app).get_usd_rub()
        except ExchangeRateUnavailableError:
            # Курс недоступен: сохраняем без стоимости, догонит
            # периодическая задача (fallback).
            logger.warning("delivery_cost_deferred", parcel_id=str(message.id))
        else:
            parcel.delivery_cost_rub = calculate_delivery_cost(
                parcel.weight, parcel.content_value_usd, rate
            )
            await repo.commit()
            # Лог расчёта в MongoDB: id посылки, тип, стоимость, дата.
            parcel_type = await ParcelTypeRepository(session).get_by_id(message.type_id)
            await DeliveryCostLogService(app.state.mongo_db).log_calculation(
                parcel_id=parcel.id,
                parcel_type_id=message.type_id,
                parcel_type=parcel_type.name,
                cost_rub=parcel.delivery_cost_rub,
            )

        logger.info("parcel_saved_by_worker", parcel_id=str(message.id))


async def handle_message(app: FastAPI, message: AbstractIncomingMessage) -> None:
    """Разобрать одно сообщение брокера и применить ack/nack/reject.

    Битое сообщение (не парсится в схему) отвергается без requeue —
    иначе оно зациклит воркер. Ошибки обработки (БД и т.п.) возвращают
    сообщение в очередь для повторной попытки.
    """
    try:
        payload = ParcelRegistrationMessage.model_validate_json(message.body)
    except ValidationError:
        logger.error("parcel_registration_invalid_message")
        await message.reject(requeue=False)
        return

    try:
        await process_registration(app, payload)
    except Exception:
        logger.exception("parcel_registration_failed", parcel_id=str(payload.id))
        await message.nack(requeue=True)
        return

    await message.ack()


async def _consumer_loop(app: FastAPI) -> None:
    """Бесконечный цикл потребления с переживанием сбоев подключения."""
    while True:
        try:
            channel = await app.state.rabbitmq_connection.channel()
            await channel.set_qos(prefetch_count=settings.rabbitmq_prefetch_count)
            queue = await channel.declare_queue(settings.rabbitmq_queue, durable=True)
            logger.info(
                "parcel_worker_started",
                queue=settings.rabbitmq_queue,
                prefetch=settings.rabbitmq_prefetch_count,
            )
            async with queue.iterator() as iterator:
                async for message in iterator:
                    await handle_message(app, message)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("parcel_worker_connection_error")
            await asyncio.sleep(5)


async def drain_registration_queue(app: FastAPI) -> int:
    """Забрать и обработать все скопившиеся в очереди сообщения.

    Вспомогательный режим для тестов и отладки: та же обработка, что
    у постоянного воркера, но одноразовым прогоном до пустой очереди.

    Returns:
        Количество обработанных сообщений.
    """
    queue = await app.state.rabbitmq_channel.declare_queue(settings.rabbitmq_queue, durable=True)
    processed = 0
    while True:
        message = await queue.get(fail=False)
        if message is None:
            break
        await handle_message(app, message)
        processed += 1
    return processed


def start_parcel_worker(app: FastAPI) -> asyncio.Task[None] | None:
    """Запустить воркер фоновым task'ом (если включён настройкой)."""
    if not settings.parcel_worker_enabled:
        logger.info("parcel_worker_disabled")
        return None
    return asyncio.create_task(_consumer_loop(app))


async def stop_parcel_worker(task: asyncio.Task[None] | None) -> None:
    """Корректно остановить воркер при shutdown."""
    if task is None:
        return
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    logger.info("parcel_worker_stopped")
