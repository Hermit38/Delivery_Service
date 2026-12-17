"""Периодическая задача расчёта стоимости доставки.

Запускается фоновым asyncio-task'ом в lifespan процесса worker (отдельный
контейнер, см. worker_main.py) раз в cost_calculation_interval_seconds
(по ТЗ — 5 минут) и обрабатывает пачку необработанных посылок.
В api-воркерах gunicorn'а задача отключена (COST_CALCULATION_ENABLED=false).
Гонки с ручным запуском безопасны за счёт FOR UPDATE SKIP LOCKED
в репозитории.

Ручной запуск вне расписания — эндпоинт POST /tasks/calculate-delivery-cost,
он использует тот же DeliveryCostService.
"""

import asyncio

from fastapi import FastAPI

from delivery_service.core.config import settings
from delivery_service.core.logging import get_logger
from delivery_service.services.delivery_cost import DeliveryCostService
from delivery_service.services.delivery_cost_log import DeliveryCostLogService
from delivery_service.services.exchange_rate import build_exchange_rate_service

logger = get_logger(__name__)


async def run_calculation_once(app: FastAPI) -> int:
    """Единоразовый прогон расчёта (общая логика для задачи и отладки)."""
    async with app.state.db_session_factory() as session:
        service = DeliveryCostService(
            db=session,
            exchange_rates=build_exchange_rate_service(app),
            cost_log=DeliveryCostLogService(app.state.mongo_db),
        )
        return await service.calculate_unprocessed()


async def _calculation_loop(app: FastAPI) -> None:
    """Бесконечный цикл периодического расчёта с защитой от падений."""
    interval = settings.cost_calculation_interval_seconds
    while True:
        await asyncio.sleep(interval)
        try:
            processed = await run_calculation_once(app)
            if processed:
                logger.info("periodic_calculation_done", processed=processed)
        except Exception:
            logger.exception("periodic_calculation_failed")


def start_periodic_tasks(app: FastAPI) -> asyncio.Task[None] | None:
    """Запустить фоновые задачи (если включены настройкой)."""
    if not settings.cost_calculation_enabled:
        logger.info("periodic_tasks_disabled")
        return None
    task = asyncio.create_task(_calculation_loop(app))
    logger.info("periodic_tasks_started", interval=settings.cost_calculation_interval_seconds)
    return task


async def stop_periodic_tasks(task: asyncio.Task[None] | None) -> None:
    """Корректно остановить фоновые задачи при shutdown."""
    if task is None:
        return
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    logger.info("periodic_tasks_stopped")
