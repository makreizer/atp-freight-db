"""add client tier column, index and trip notes

Revision ID: 0002_client_tier_trip_notes
Revises: 0001_initial_schema
Create Date: 2026-12-28 10:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_client_tier_trip_notes"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("clients", sa.Column("tier", sa.String(length=20), nullable=True))
    op.create_index("idx_clients_tier", "clients", ["tier"])
    op.add_column("trips", sa.Column("notes", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("trips", "notes")
    op.drop_index("idx_clients_tier", table_name="clients")
    op.drop_column("clients", "tier")
