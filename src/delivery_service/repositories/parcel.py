"""Репозитории работы с БД: только SQL, без бизнес-логики."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import lazyload

from delivery_service.models import Parcel, ParcelType


class ParcelRepository:
    """CRUD и выборки посылок."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        id: uuid.UUID | None = None,
        session_id: uuid.UUID,
        name: str,
        weight,
        type_id: int,
        content_value_usd,
    ) -> Parcel:
        """Создать посылку, привязанную к сессии владельца.

        id можно передать явно (воркер сохраняет с id из сообщения
        брокера, чтобы он совпал с id, выданным клиенту при регистрации).
        """
        parcel = Parcel(
            session_id=session_id,
            name=name,
            weight=weight,
            type_id=type_id,
            content_value_usd=content_value_usd,
        )
        if id is not None:
            parcel.id = id
        self._session.add(parcel)
        await self._session.commit()
        await self._session.refresh(parcel)
        return parcel

    async def get_by_id(self, parcel_id: uuid.UUID) -> Parcel | None:
        """Найти посылку по id (тип подгружается joined-загрузкой)."""
        result = await self._session.execute(select(Parcel).where(Parcel.id == parcel_id))
        return result.scalar_one_or_none()

    async def get_unprocessed(self, limit: int) -> Sequence[Parcel]:
        """Выбрать посылки без рассчитанной стоимости доставки.

        FOR UPDATE SKIP LOCKED: строки блокируются до конца транзакции,
        поэтому параллельные исполнители (периодическая задача воркера,
        ручной запуск через отладочный эндпоинт) не возьмут одни и те же
        посылки.
        Joined-загрузка типа отключена: PostgreSQL не позволяет FOR UPDATE
        на nullable-стороне outer join, да и тип для расчёта не нужен.
        """
        result = await self._session.execute(
            select(Parcel)
            .where(Parcel.delivery_cost_rub.is_(None))
            .order_by(Parcel.created_at)
            .limit(limit)
            .options(lazyload(Parcel.type))
            .with_for_update(skip_locked=True)
        )
        return result.scalars().all()

    async def commit(self) -> None:
        """Зафиксировать накопленные в сессии изменения."""
        await self._session.commit()

    async def bind_company(self, parcel_id: uuid.UUID, company_id: int) -> int:
        """Атомарно закрепить посылку за транспортной компанией.

        UPDATE ... WHERE company_id IS NULL: при гонке конкурентных запросов
        условие проверяется под блокировкой строки, поэтому успешна ровно
        одна привязка — остальные затронут 0 строк.

        Returns:
            Число обновлённых строк: 1 — посылка закреплена,
            0 — уже закреплена за другой компанией (или не существует).
        """
        result = await self._session.execute(
            update(Parcel)
            .where(Parcel.id == parcel_id, Parcel.company_id.is_(None))
            .values(company_id=company_id)
        )
        await self._session.commit()
        return result.rowcount or 0

    async def list_by_session(
        self,
        session_id: uuid.UUID,
        *,
        type_id: int | None,
        has_delivery_cost: bool | None,
        offset: int,
        limit: int,
    ) -> tuple[Sequence[Parcel], int]:
        """Список посылок сессии с фильтрами и пагинацией.

        Returns:
            Кортеж (элементы страницы, общее количество по фильтру).
        """
        query = select(Parcel).where(Parcel.session_id == session_id)
        count_query = (
            select(func.count()).select_from(Parcel).where(Parcel.session_id == session_id)
        )

        if type_id is not None:
            query = query.where(Parcel.type_id == type_id)
            count_query = count_query.where(Parcel.type_id == type_id)
        if has_delivery_cost is not None:
            cost_filter = (
                Parcel.delivery_cost_rub.is_not(None)
                if has_delivery_cost
                else Parcel.delivery_cost_rub.is_(None)
            )
            query = query.where(cost_filter)
            count_query = count_query.where(cost_filter)

        total = (await self._session.execute(count_query)).scalar_one()
        result = await self._session.execute(
            query.order_by(Parcel.created_at.desc()).offset(offset).limit(limit)
        )
        return result.scalars().all(), total


class ParcelTypeRepository:
    """Справочник типов посылок."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_all(self) -> Sequence[ParcelType]:
        """Получить все типы посылок."""
        result = await self._session.execute(select(ParcelType).order_by(ParcelType.id))
        return result.scalars().all()

    async def get_by_id(self, type_id: int) -> ParcelType | None:
        """Найти тип посылки по id."""
        result = await self._session.execute(select(ParcelType).where(ParcelType.id == type_id))
        return result.scalar_one_or_none()
