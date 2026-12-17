"""Колонка company_id у посылок (привязка к транспортной компании)

Revision ID: 0003_parcel_company_id
Revises: 0002_seed_types
Create Date: 2026-12-07

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_parcel_company_id"
down_revision: str | None = "0002_seed_types"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("parcels", sa.Column("company_id", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("parcels", "company_id")
