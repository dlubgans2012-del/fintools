"""Initialize local interface preferences."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.schema import CreateTable

from backend.storage.database import StorageSetupError

revision = "0001_preferences"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    table = sa.Table(
        "preferences",
        sa.MetaData(),
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("theme", sa.String, nullable=False),
        sa.Column("sidebar_collapsed", sa.Boolean, nullable=False),
        sa.Column("capital_period", sa.String, nullable=False),
        sa.Column("allocation_view", sa.String, nullable=False),
        sa.Column("passive_view", sa.String, nullable=False),
        sa.Column("cash_flow_view", sa.String, nullable=False),
        sa.CheckConstraint("id = 1", name="preferences_singleton"),
    )
    connection = op.get_bind()
    create_table = CreateTable(table)
    if op.get_context().as_sql or not sa.inspect(connection).has_table(table.name):
        op.execute(create_table)
    else:
        # Old releases could commit the table before recording this revision.
        # Accept only the original schema and keep any settings already present.
        existing = connection.exec_driver_sql(
            "SELECT sql FROM sqlite_schema WHERE type = 'table' AND name = 'preferences'"
        ).scalar_one_or_none()
        expected = str(create_table.compile(connection))
        if existing is None or "".join(existing.split()) != "".join(expected.split()):
            raise StorageSetupError(
                "Unversioned preferences table has an unexpected schema. "
                "Keep the settings database for manual recovery."
            )
        if connection.execute(sa.select(table.c.id)).scalar_one_or_none() == 1:
            return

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
