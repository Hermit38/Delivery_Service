"""Движок и фабрика сессий SQLAlchemy (async).

Создаются один раз при старте приложения (lifespan), далее переиспользуются
пулом соединений. Запрещено создавать engine/session на уровне эндпоинтов.
"""

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from delivery_service.core.config import settings


def create_engine() -> AsyncEngine:
    """Создать async-движок с пулом соединений."""
    return create_async_engine(
        settings.database_url,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,  # проверка соединения перед выдачей из пула
        pool_recycle=1800,  # пересоздание долгоживущих соединений
        echo=settings.debug,
    )


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Создать фабрику сессий поверх движка."""
    return async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
        autoflush=False,
    )
