"""Initialize local interface preferences."""

import sqlalchemy as sa
from alembic import op

revision = "0001_preferences"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    table = op.create_table(
        "preferences",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("theme", sa.String, nullable=False),
        sa.Column("sidebar_collapsed", sa.Boolean, nullable=False),
        sa.Column("capital_period", sa.String, nullable=False),
        sa.Column("allocation_view", sa.String, nullable=False),
        sa.Column("passive_view", sa.String, nullable=False),
        sa.Column("cash_flow_view", sa.String, nullable=False),
        sa.CheckConstraint("id = 1", name="preferences_singleton"),
    )
    op.bulk_insert(
        table,
        [
            {
                "id": 1,
                "theme": "dark",
                "sidebar_collapsed": False,
                "capital_period": "1y",
                "allocation_view": "categories",
                "passive_view": "trend",
                "cash_flow_view": "chart",
            }
        ],
    )


def downgrade() -> None:
    op.drop_table("preferences")
