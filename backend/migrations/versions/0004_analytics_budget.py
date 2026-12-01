"""Add reporting categories and monthly plans without rewriting journal rows."""

import sqlalchemy as sa
from alembic import op

revision = "0004_analytics_budget"
down_revision = "0003_ledger_integrity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Inline referencing column is supported by SQLite with a NULL default.
    op.execute(
        "ALTER TABLE ledger_categories ADD COLUMN parent_code TEXT REFERENCES ledger_categories(code)"
    )
    op.add_column("ledger_categories", sa.Column("income_source", sa.Text()))
    op.add_column("ledger_categories", sa.Column("archived_at", sa.Text()))
    categories = sa.table(
        "ledger_categories",
        sa.column("code"),
        sa.column("name"),
        sa.column("kind"),
        sa.column("income_source"),
    )
    op.execute(
        categories.update()
        .where(categories.c.code == "salary")
        .values(income_source="active")
    )
    op.execute(
        categories.update()
        .where(categories.c.code == "other")
        .values(income_source="unclassified")
    )
    for code, name in (
        ("salary", "Заработная плата"),
        ("food", "Продукты"),
        ("tax", "Налоги"),
        ("interest", "Проценты по кредитам"),
    ):
        op.execute(
            categories.update().where(categories.c.code == code).values(name=name)
        )
    op.bulk_insert(
        categories,
        [
            {"code": code, "name": name, "kind": kind, "income_source": source}
            for code, name, kind, source in [
                ("bonus", "Премии", "income", "active"),
                ("extra_work", "Дополнительный заработок", "income", "active"),
                ("bank_interest", "Процентный доход", "income", "passive"),
                ("dividends", "Дивиденды", "income", "passive"),
                ("coupons", "Купонный доход", "income", "passive"),
                ("rent", "Аренда", "income", "passive"),
                ("other_passive", "Прочий пассивный доход", "income", "passive"),
                ("utilities", "Коммунальные услуги", "expense", None),
                ("restaurants", "Рестораны", "expense", None),
                ("travel", "Путешествия", "expense", None),
                ("entertainment", "Развлечения", "expense", None),
                ("education", "Образование", "expense", None),
                ("shopping", "Покупки", "expense", None),
            ]
        ],
    )
    op.create_table(
        "monthly_budgets",
        sa.Column("month", sa.Text(), primary_key=True),
        sa.Column(
            "currency_code",
            sa.Text(),
            sa.ForeignKey("currencies.code"),
            primary_key=True,
        ),
        sa.Column("scope", sa.Text(), primary_key=True),
        sa.Column("category_code", sa.Text(), sa.ForeignKey("ledger_categories.code")),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "(scope = '' AND category_code IS NULL) OR "
            "(scope <> '' AND category_code IS NOT NULL AND scope = category_code)",
            name="monthly_budget_scope",
        ),
        sa.CheckConstraint(
            "typeof(amount_minor) = 'integer' AND amount_minor BETWEEN 0 AND 9223372036854775807",
            name="monthly_budget_amount",
        ),
    )
    op.create_index(
        "ix_analytics_posted_date",
        "financial_events",
        ["status", "effective_date", "id"],
    )
    op.create_index(
        "ix_analytics_line_category", "journal_lines", ["category_code", "event_id"]
    )


def downgrade() -> None:
    raise RuntimeError("Downgrade would discard budget and category data.")
