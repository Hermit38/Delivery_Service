"""Создание таблиц parcel_types и parcels

Revision ID: 0001_init
Revises:
Create Date: 2026-11-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_init"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "parcel_types",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parcel_types")),
        sa.UniqueConstraint("name", name=op.f("uq_parcel_types_name")),
    )
    op.create_table(
        "parcels",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("weight", sa.Numeric(10, 3), nullable=False),
        sa.Column("content_value_usd", sa.Numeric(12, 2), nullable=False),
        sa.Column("delivery_cost_rub", sa.Numeric(12, 2), nullable=True),
        sa.Column("type_id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["type_id"],
            ["parcel_types.id"],
            name=op.f("fk_parcels_type_id_parcel_types"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_parcels")),
    )
    op.create_index(op.f("ix_parcels_session_id"), "parcels", ["session_id"])


def downgrade() -> None:
    op.drop_index(op.f("ix_parcels_session_id"), table_name="parcels")
    op.drop_table("parcels")
    op.drop_table("parcel_types")
