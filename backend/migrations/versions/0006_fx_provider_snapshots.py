"""Retain validated public FX responses for replay and inspection."""

import sqlalchemy as sa
from alembic import op

revision = "0006_fx_provider_snapshots"
down_revision = "0005_multicurrency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fx_provider_responses",
        sa.Column(
            "source_id", sa.Text(), sa.ForeignKey("fx_sources.id"), primary_key=True
        ),
        sa.Column("payload_hash", sa.Text(), primary_key=True),
        sa.Column("body", sa.LargeBinary(), nullable=False),
        sa.Column("first_retrieved_at", sa.Text(), nullable=False),
        sa.Column("adapter_version", sa.Text(), nullable=False),
    )
    for action in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER fx_provider_responses_no_{action.lower()} "
            f"BEFORE {action} ON fx_provider_responses "
            "BEGIN SELECT RAISE(ABORT, 'FX response is immutable'); END"
        )


def downgrade() -> None:
    raise RuntimeError("Downgrade would erase the original FX responses.")
