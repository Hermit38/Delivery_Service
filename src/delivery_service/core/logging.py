"""Настройка структурированного логирования приложения (structlog).

Единая точка конфигурации: вызвать setup_logging() один раз при старте
(lifespan приложения), далее в модулях использовать get_logger(__name__).
Логи через print в проекте не используются.

В debug-режиме — цветной консольный вывод, в проде — JSON для сборщиков логов.
"""

import logging
import sys

import structlog


def setup_logging(log_level: str = "info", json_format: bool = False) -> None:
    """Настроить structlog и stdlib logging.

    Args:
        log_level: Уровень логирования (debug, info, warning, error, critical).
        json_format: True — логи в JSON (продакшен), False — читаемый консольный вывод.
    """
    level = getattr(logging, log_level.upper(), logging.INFO)

    # UTF-8 в stdout, чтобы кириллица не ломалась в консоли Windows
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    renderer: structlog.types.Processor
    if json_format:
        renderer = structlog.processors.JSONRenderer(ensure_ascii=False)
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=True)

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *shared_processors,
            structlog.processors.format_exc_info,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(level)
    root_logger.handlers.clear()
    root_logger.addHandler(handler)


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Получить именованный structlog-логгер модуля."""
    return structlog.get_logger(name)
