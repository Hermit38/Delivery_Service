"""Pydantic-схемы служебных эндпоинтов."""

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Ответ проверки живости сервиса."""

    status: str = Field(description="Статус сервиса", examples=["ok"])
