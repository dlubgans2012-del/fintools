"""Record correction reasons and explicit zero opening confirmations."""

import sqlalchemy as sa
from alembic import op

revision = "0003_ledger_integrity"
down_revision = "0002_ledger"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("opening_zero_confirmed_on", sa.Date()))
    op.add_column("financial_events", sa.Column("correction_reason", sa.Text()))


def downgrade() -> None:
    raise RuntimeError("Downgrade would discard accounting evidence.")
