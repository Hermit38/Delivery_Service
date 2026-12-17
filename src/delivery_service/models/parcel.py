"""ORM-модели посылок и их типов."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import BigInteger, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from delivery_service.models.base import Base


class ParcelType(Base):
    """Справочник типов посылок (одежда, электроника, разное)."""

    __tablename__ = "parcel_types"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)

    parcels: Mapped[list["Parcel"]] = relationship(back_populates="type")


class Parcel(Base):
    """Посылка, зарегистрированная пользователем в рамках его сессии."""

    __tablename__ = "parcels"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    weight: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    content_value_usd: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    delivery_cost_rub: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)

    type_id: Mapped[int] = mapped_column(
        ForeignKey("parcel_types.id", ondelete="RESTRICT"),
        nullable=False,
    )
    type: Mapped[ParcelType] = relationship(back_populates="parcels", lazy="joined")

    # Владелец посылки — анонимная сессия (без авторизации)
    session_id: Mapped[uuid.UUID] = mapped_column(nullable=False, index=True)

    # Транспортная компания, закрепившая посылку за собой (NULL — свободна).
    # Заполняется атомарно (UPDATE ... WHERE company_id IS NULL), гонки
    # решаются на уровне БД — побеждает первая обратившаяся компания.
    company_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
