"""Клиент Redis (async) с пулом соединений.

Клиент создаётся один раз при старте приложения (lifespan) с пулом
max_connections и переиспользуется всеми эндпоинтами. Не создавать
новое подключение на каждый запрос.
"""

from redis.asyncio import Redis

from delivery_service.core.config import settings


def create_redis_client() -> Redis:
    """Создать async-клиент Redis с пулом соединений."""
    return Redis.from_url(
        settings.redis_url,
        max_connections=50,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )
