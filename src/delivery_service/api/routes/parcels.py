"""Роуты API посылок: только HTTP, бизнес-логика — в сервисном слое."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from delivery_service.api.deps import ParcelServiceDep, SessionId
from delivery_service.schemas import (
    ParcelBindRequest,
    ParcelCreatedResponse,
    ParcelCreateRequest,
    ParcelListQuery,
    ParcelListResponse,
    ParcelResponse,
    ParcelTypeResponse,
)

router = APIRouter(tags=["parcels"])


@router.post(
    "/parcels",
    response_model=ParcelCreatedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Зарегистрировать посылку",
)
async def register_parcel(
    data: ParcelCreateRequest,
    service: ParcelServiceDep,
    session_id: SessionId,
) -> ParcelCreatedResponse:
    """Регистрация посылки: название, вес, тип, стоимость содержимого в $.

    Посылка не пишется в БД напрямую: сообщение публикуется в RabbitMQ,
    воркер сохраняет её и рассчитывает стоимость доставки. В ответе —
    id посылки, доступный только пользователю, подавшему запрос,
    в рамках его сессии.
    """
    return await service.register(data, session_id)


@router.get(
    "/parcel-types",
    response_model=list[ParcelTypeResponse],
    summary="Получить все типы посылок",
)
async def get_parcel_types(service: ParcelServiceDep) -> list[ParcelTypeResponse]:
    """Справочник типов посылок с id (одежда, электроника, разное)."""
    return await service.get_types()


@router.get(
    "/parcels",
    response_model=ParcelListResponse,
    summary="Получить список своих посылок",
)
async def list_parcels(
    service: ParcelServiceDep,
    session_id: SessionId,
    query: Annotated[ParcelListQuery, Query()],
) -> ParcelListResponse:
    """Список посылок текущей сессии со всеми полями.

    Поддерживает пагинацию (page, page_size) и фильтры:
    по типу (type_id) и по факту рассчитанной стоимости (has_delivery_cost).
    Если стоимость доставки ещё не рассчитана — поле delivery_cost
    содержит «Не рассчитано».
    """
    return await service.list_parcels(session_id, query)


@router.get(
    "/parcels/{parcel_id}",
    response_model=ParcelResponse,
    summary="Получить данные о посылке по id",
)
async def get_parcel(
    parcel_id: uuid.UUID,
    service: ParcelServiceDep,
    session_id: SessionId,
) -> ParcelResponse:
    """Данные посылки: название, вес, тип, стоимость, стоимость доставки.

    Доступна только посылка, зарегистрированная в текущей сессии,
    иначе — 404.
    """
    return await service.get_parcel(parcel_id, session_id)


@router.post(
    "/parcels/{parcel_id}/bind",
    response_model=ParcelResponse,
    summary="Закрепить посылку за транспортной компанией",
)
async def bind_parcel_to_company(
    parcel_id: uuid.UUID,
    data: ParcelBindRequest,
    service: ParcelServiceDep,
) -> ParcelResponse:
    """Привязка посылки к транспортной компании (id — любое положительное число).

    Привязка атомарна: при конкурентных запросах посылку закрепляет
    первая обратившаяся компания, остальные получают 409 Conflict.
    Несуществующая посылка — 404.
    """
    return await service.bind_company(parcel_id, data.company_id)
