"""Сервисный слой: бизнес-логика посылок."""

import uuid

from fastapi import HTTPException, status

from delivery_service.core.logging import get_logger
from delivery_service.external.rabbitmq import ParcelRegistrationPublisher
from delivery_service.models import Parcel
from delivery_service.repositories import ParcelRepository, ParcelTypeRepository
from delivery_service.schemas import (
    ParcelCreatedResponse,
    ParcelCreateRequest,
    ParcelListQuery,
    ParcelListResponse,
    ParcelRegistrationMessage,
    ParcelResponse,
    ParcelTypeResponse,
)

logger = get_logger(__name__)

NOT_CALCULATED = "Не рассчитано"


def _to_response(parcel: Parcel) -> ParcelResponse:
    """Собрать ответ из ORM-модели (тип подгружен joined-загрузкой)."""
    return ParcelResponse(
        id=parcel.id,
        name=parcel.name,
        weight=parcel.weight,
        type_id=parcel.type_id,
        type_name=parcel.type.name,
        content_value_usd=parcel.content_value_usd,
        delivery_cost=(
            str(parcel.delivery_cost_rub)
            if parcel.delivery_cost_rub is not None
            else NOT_CALCULATED
        ),
        company_id=parcel.company_id,
    )


class ParcelService:
    """Операции над посылками в рамках пользовательской сессии."""

    def __init__(
        self,
        parcels: ParcelRepository,
        types: ParcelTypeRepository,
        publisher: ParcelRegistrationPublisher,
    ) -> None:
        self._parcels = parcels
        self._types = types
        self._publisher = publisher

    async def register(
        self, data: ParcelCreateRequest, session_id: uuid.UUID
    ) -> ParcelCreatedResponse:
        """Зарегистрировать посылку через брокер сообщений.

        Прямой записи в БД нет: сообщение публикуется в RabbitMQ, воркер
        сохраняет посылку и рассчитывает стоимость доставки. id посылки
        генерируется здесь и передаётся в сообщение — клиент получает его
        сразу, до обработки воркером.
        """
        parcel_type = await self._types.get_by_id(data.type_id)
        if parcel_type is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Тип посылки с id={data.type_id} не найден",
            )

        message = ParcelRegistrationMessage(
            id=uuid.uuid4(),
            session_id=session_id,
            name=data.name,
            weight=data.weight,
            type_id=data.type_id,
            content_value_usd=data.content_value_usd,
        )
        await self._publisher.publish(message)
        return ParcelCreatedResponse(id=message.id)

    async def get_types(self) -> list[ParcelTypeResponse]:
        """Получить справочник типов посылок."""
        types = await self._types.get_all()
        return [ParcelTypeResponse.model_validate(t) for t in types]

    async def list_parcels(
        self, session_id: uuid.UUID, query: ParcelListQuery
    ) -> ParcelListResponse:
        """Получить посылки текущей сессии с пагинацией и фильтрами."""
        parcels, total = await self._parcels.list_by_session(
            session_id,
            type_id=query.type_id,
            has_delivery_cost=query.has_delivery_cost,
            offset=(query.page - 1) * query.page_size,
            limit=query.page_size,
        )
        return ParcelListResponse(
            items=[_to_response(p) for p in parcels],
            total=total,
            page=query.page,
            page_size=query.page_size,
        )

    async def get_parcel(self, parcel_id: uuid.UUID, session_id: uuid.UUID) -> ParcelResponse:
        """Получить посылку по id — только если она принадлежит сессии.

        Чужая посылка и несуществующая неразличимы (404), чтобы
        не раскрывать факт существования чужих id.
        """
        parcel = await self._parcels.get_by_id(parcel_id)
        if parcel is None or parcel.session_id != session_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Посылка не найдена",
            )
        return _to_response(parcel)

    async def bind_company(self, parcel_id: uuid.UUID, company_id: int) -> ParcelResponse:
        """Закрепить посылку за транспортной компанией.

        Привязку выполняет компания (внешняя сторона), поэтому проверки
        сессии-владельца нет. Гарантия «первая обратившаяся компания
        закрепляет посылку за собой» обеспечивается атомарным
        UPDATE ... WHERE company_id IS NULL в репозитории: при гонке
        успешен ровно один запрос, остальные получают 409.
        """
        parcel = await self._parcels.get_by_id(parcel_id)
        if parcel is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Посылка не найдена",
            )

        updated = await self._parcels.bind_company(parcel_id, company_id)
        if updated == 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Посылка уже закреплена за другой транспортной компанией",
            )

        logger.info("parcel_bound_to_company", parcel_id=str(parcel_id), company_id=company_id)
        response = _to_response(parcel)
        response.company_id = company_id
        return response
