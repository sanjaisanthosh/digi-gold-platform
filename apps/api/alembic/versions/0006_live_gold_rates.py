"""Live gold rate metadata columns and expanded purity constraint.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.add_column(
        "gold_rates",
        sa.Column("source", sa.String(20), nullable=False, server_default="manual"),
    )
    op.add_column("gold_rates", sa.Column("city", sa.String(60)))
    op.add_column("gold_rates", sa.Column("base_price_per_gram", sa.Numeric(12, 2)))
    op.add_column("gold_rates", sa.Column("gst_amount_per_gram", sa.Numeric(12, 2)))
    op.add_column("gold_rates", sa.Column("price_for_10g", sa.Numeric(14, 2)))
    op.add_column("gold_rates", sa.Column("price_for_100g", sa.Numeric(14, 2)))
    op.add_column("gold_rates", sa.Column("market_timestamp", TS))
    op.add_column("gold_rates", sa.Column("rate_metadata", pg.JSONB))

    op.drop_constraint("ck_gold_rates_purity", "gold_rates", type_="check")
    op.create_check_constraint(
        "purity",
        "gold_rates",
        "purity IN ('14K', '18K', '22K', '24K')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_gold_rates_purity", "gold_rates", type_="check")
    op.create_check_constraint("purity", "gold_rates", "purity IN ('22K', '24K')")
    for column in (
        "rate_metadata",
        "market_timestamp",
        "price_for_100g",
        "price_for_10g",
        "gst_amount_per_gram",
        "base_price_per_gram",
        "city",
        "source",
    ):
        op.drop_column("gold_rates", column)
