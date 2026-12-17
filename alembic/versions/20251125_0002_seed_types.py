"""Сид справочника типов посылок (одежда, электроника, разное)

Revision ID: 0002_seed_types
Revises: 0001_init
Create Date: 2026-11-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_seed_types"
down_revision: str | None = "0001_init"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

parcel_types = sa.table(
    "parcel_types",
    sa.column("id", sa.Integer),
    sa.column("name", sa.String),
)

SEED_TYPES = [
    {"id": 1, "name": "одежда"},
    {"id": 2, "name": "электроника"},
    {"id": 3, "name": "разное"},
]


def upgrade() -> None:
    op.bulk_insert(parcel_types, SEED_TYPES)


def downgrade() -> None:
    ids = [t["id"] for t in SEED_TYPES]
    op.execute(sa.delete(parcel_types).where(parcel_types.c.id.in_(ids)))
