"""populate client tier from requests history and add check constraint

Revision ID: 0003_populate_client_tier
Revises: 0002_client_tier_trip_notes
Create Date: 2026-12-28 10:15:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_populate_client_tier"
down_revision: Union[str, None] = "0002_client_tier_trip_notes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE clients c
        SET tier = CASE
            WHEN COALESCE(stats.req_count, 0) >= 20 THEN 'vip'
            WHEN COALESCE(stats.req_count, 0) >= 12 THEN 'regular'
            ELSE 'standard'
        END
        FROM (
            SELECT client_id, COUNT(*) AS req_count
            FROM transport_requests
            GROUP BY client_id
        ) AS stats
        WHERE c.id = stats.client_id;
        """
    )
    op.execute("UPDATE clients SET tier = 'standard' WHERE tier IS NULL;")

    op.alter_column(
        "clients",
        "tier",
        existing_type=sa.String(length=20),
        nullable=False,
        server_default=sa.text("'standard'"),
    )
    op.create_check_constraint(
        "chk_client_tier",
        "clients",
        "tier IN ('standard', 'regular', 'vip')",
    )


def downgrade() -> None:
    op.drop_constraint("chk_client_tier", "clients", type_="check")
    op.alter_column(
        "clients",
        "tier",
        existing_type=sa.String(length=20),
        nullable=True,
        server_default=None,
    )
    op.execute("UPDATE clients SET tier = NULL;")
