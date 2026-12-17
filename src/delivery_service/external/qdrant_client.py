"""Клиент векторной БД Qdrant (для RAG-поиска).

Создаётся один раз при старте приложения (lifespan) и переиспользуется.
"""

from qdrant_client import AsyncQdrantClient

from delivery_service.core.config import settings


def create_qdrant_client() -> AsyncQdrantClient:
    """Создать async-клиент Qdrant."""
    return AsyncQdrantClient(
        url=settings.qdrant_url,
        timeout=10,
        check_compatibility=False,  # версия сервера зафиксирована в docker-compose
    )
