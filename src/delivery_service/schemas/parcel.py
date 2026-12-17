"""Pydantic-схемы запросов и ответов API посылок."""

import uuid
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class ParcelCreateRequest(BaseModel):
    """Данные для регистрации посылки."""

    name: Annotated[str, Field(min_length=1, max_length=255, description="Название посылки")]
    weight: Annotated[Decimal, Field(gt=0, description="Вес в кг")]
    type_id: Annotated[int, Field(gt=0, description="ID типа посылки")]
    content_value_usd: Annotated[
        Decimal, Field(ge=0, description="Стоимость содержимого в долларах")
    ]


class ParcelCreatedResponse(BaseModel):
    """Ответ при регистрации: id посылки, доступный только в рамках сессии."""

    id: uuid.UUID = Field(description="Индивидуальный ID посылки")


class ParcelRegistrationMessage(BaseModel):
    """Сообщение в брокер для регистрации посылки воркером.

    id генерируется на API-стороне до публикации, чтобы клиент сразу
    получил его в ответе, не дожидаясь обработки воркером.
    """

    id: uuid.UUID
    session_id: uuid.UUID
    name: str
    weight: Decimal
    type_id: int
    content_value_usd: Decimal


class ParcelBindRequest(BaseModel):
    """Привязка посылки к транспортной компании."""

    company_id: Annotated[
        int, Field(gt=0, description="ID транспортной компании (любое положительное число)")
    ]


class ParcelTypeResponse(BaseModel):
    """Тип посылки из справочника."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class ParcelResponse(BaseModel):
    """Полные данные посылки."""

    id: uuid.UUID
    name: str
    weight: Decimal = Field(description="Вес в кг")
    type_id: int
    type_name: str = Field(description="Название типа посылки")
    content_value_usd: Decimal = Field(description="Стоимость содержимого в долларах")
    delivery_cost: str = Field(description="Стоимость доставки в рублях или 'Не рассчитано'")
    company_id: int | None = Field(
        default=None, description="ID закрепившей транспортной компании (null — не закреплена)"
    )


class ParcelListResponse(BaseModel):
    """Список посылок с пагинацией."""

    items: list[ParcelResponse]
    total: int = Field(description="Общее количество посылок по фильтру")
    page: int = Field(description="Текущая страница")
    page_size: int = Field(description="Размер страницы")


class ParcelListQuery(BaseModel):
    """Query-параметры списка посылок: пагинация и фильтры."""

    page: Annotated[int, Field(default=1, ge=1, description="Номер страницы")]
    page_size: Annotated[int, Field(default=10, ge=1, le=100, description="Размер страницы")]
    type_id: Annotated[int | None, Field(default=None, gt=0, description="Фильтр по типу")] = None
    has_delivery_cost: Annotated[
        bool | None,
        Field(default=None, description="Фильтр: стоимость доставки рассчитана или нет"),
    ] = None
