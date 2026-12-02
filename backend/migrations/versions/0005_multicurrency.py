"""Extend the reference catalog and preserve versioned FX inputs."""

import sqlalchemy as sa
from alembic import op

revision = "0005_multicurrency"
down_revision = "0004_analytics_budget"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "currencies", sa.Column("symbol", sa.Text(), nullable=False, server_default="")
    )
    op.add_column(
        "currencies",
        sa.Column("active", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column("accounts", sa.Column("opening_zero_recorded_at", sa.Text()))
    for code, symbol in (
        ("USD", "$"),
        ("EUR", "€"),
        ("RUB", "₽"),
        ("UZS", "сум"),
        ("THB", "฿"),
        ("VND", "₫"),
    ):
        op.execute(
            sa.text("UPDATE currencies SET symbol=:symbol WHERE code=:code").bindparams(
                symbol=symbol, code=code
            )
        )
    op.create_table(
        "fx_sources",
        sa.Column("id", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("url", sa.Text()),
    )
    op.create_table(
        "fx_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "source_id", sa.Text(), sa.ForeignKey("fx_sources.id"), nullable=False
        ),
        sa.Column("dataset_key", sa.Text(), nullable=False),
        sa.Column(
            "from_currency", sa.Text(), sa.ForeignKey("currencies.code"), nullable=False
        ),
        sa.Column(
            "to_currency", sa.Text(), sa.ForeignKey("currencies.code"), nullable=False
        ),
        sa.Column("rate_date", sa.Date(), nullable=False),
        sa.Column("rate", sa.Text(), nullable=False),
        sa.Column("source_rate", sa.Text(), nullable=False),
        sa.Column("source_unit", sa.Text(), nullable=False),
        sa.Column("quote_type", sa.Text(), nullable=False),
        sa.Column("quality", sa.Text(), nullable=False),
        sa.Column("source_label", sa.Text(), nullable=False),
        sa.Column("source_timezone", sa.Text()),
        sa.Column("retrieved_at", sa.Text(), nullable=False),
        sa.Column("published_at", sa.Text()),
        sa.Column("recorded_at", sa.Text(), nullable=False),
        sa.Column("manual_reason", sa.Text()),
        sa.Column(
            "supersedes_id",
            sa.Integer(),
            sa.ForeignKey("fx_observations.id"),
            unique=True,
        ),
        sa.Column("payload_hash", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "from_currency <> to_currency", name="fx_distinct_currencies"
        ),
        sa.CheckConstraint(
            "quote_type IN ('manual', 'reference')", name="fx_quote_type"
        ),
        sa.CheckConstraint(
            "quality IN ('user_provided', 'source_validated')", name="fx_quote_quality"
        ),
    )
    op.create_index(
        "ix_fx_pair_date",
        "fx_observations",
        ["from_currency", "to_currency", "rate_date", "recorded_at"],
    )
    op.create_index(
        "ix_fx_snapshot",
        "fx_observations",
        ["source_id", "dataset_key", "rate_date", "id"],
    )
    op.create_table(
        "fx_settings_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "base_currency", sa.Text(), sa.ForeignKey("currencies.code"), nullable=False
        ),
        sa.Column("max_age_days", sa.Integer(), nullable=False),
        sa.Column(
            "provider", sa.Text(), sa.ForeignKey("fx_sources.id"), nullable=False
        ),
        sa.Column("allow_downloads", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.Text(), nullable=False),
        sa.CheckConstraint("max_age_days BETWEEN 0 AND 90", name="fx_max_age_days"),
        sa.CheckConstraint("allow_downloads IN (0, 1)", name="fx_download_opt_in"),
    )
    op.create_table(
        "fx_downloads",
        sa.Column(
            "source_id", sa.Text(), sa.ForeignKey("fx_sources.id"), primary_key=True
        ),
        sa.Column("requested_date", sa.Date(), primary_key=True),
        sa.Column("started_at", sa.Text(), nullable=False),
        sa.Column("completed_at", sa.Text()),
    )
    op.bulk_insert(
        sa.table("fx_sources", sa.column("id"), sa.column("name"), sa.column("url")),
        [
            {"id": "manual", "name": "Ручной ввод", "url": None},
            {
                "id": "cbu",
                "name": "ЦБ Узбекистана",
                "url": "https://cbu.uz/en/arkhiv-kursov-valyut/veb-masteram/",
            },
            {
                "id": "cbr",
                "name": "Банк России",
                "url": "https://www.cbr.ru/development/sxml/",
            },
        ],
    )
    op.execute(
        "INSERT INTO fx_settings_versions(base_currency,max_age_days,provider,allow_downloads,recorded_at) "
        "VALUES ('USD',7,'cbu',0,'0001-01-01T00:00:00.000000+00:00')"
    )
    for table in ("fx_observations", "fx_settings_versions"):
        for action in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{action.lower()} BEFORE {action} ON {table} "
                "BEGIN SELECT RAISE(ABORT, 'FX version is immutable'); END"
            )


def downgrade() -> None:
    raise RuntimeError("Downgrade would erase FX observations and revision history.")
