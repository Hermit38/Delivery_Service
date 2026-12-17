"""Точка входа фонового воркера: воркер RabbitMQ + периодическая задача.

Отдельный процесс (свой контейнер `worker` в compose), чтобы фоновые задачи
не дублировались в каждом gunicorn-воркере api. Переиспользует lifespan
приложения — ресурсы создаются один раз, так же, как у api, но RAG-ресурсы
отключены (RAG_SUPPORT_ENABLED=false в compose): модель эмбеддингов
в память не грузится.

HTTP не обслуживается. Остановка — по SIGTERM/SIGINT (docker stop).

Запуск:
    python -m delivery_service.worker_main
"""

import asyncio
import contextlib
import signal

from delivery_service.core.logging import get_logger
from delivery_service.main import app, lifespan

logger = get_logger(__name__)


async def main() -> None:
    """Поднять ресурсы и фоновые задачи, ждать сигнала остановки."""
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        # Windows (локальная отладка): add_signal_handler недоступен, только Ctrl+C
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)

    async with lifespan(app):
        logger.info("worker_started")
        await stop.wait()

    logger.info("worker_stopped")


if __name__ == "__main__":
    asyncio.run(main())
