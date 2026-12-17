"""Импорт всех моделей — нужен, чтобы alembic видел metadata целиком."""

from delivery_service.models.base import Base
from delivery_service.models.parcel import Parcel, ParcelType

__all__ = ["Base", "Parcel", "ParcelType"]
