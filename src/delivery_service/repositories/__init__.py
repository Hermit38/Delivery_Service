"""Реэкспорт репозиториев для удобного импорта."""

from delivery_service.repositories.parcel import ParcelRepository, ParcelTypeRepository

__all__ = ["ParcelRepository", "ParcelTypeRepository"]
