"""Create the exact, append-only synthetic ledger."""

import sqlalchemy as sa
from alembic import op

revision = "0002_ledger"
down_revision = "0001_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "currencies",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("exponent", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "typeof(exponent) = 'integer' AND exponent BETWEEN 0 AND 18",
            name="currency_exponent",
        ),
        sa.CheckConstraint(
            "length(code) = 3 AND code = upper(code)", name="currency_code"
        ),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_table(
        "ledger_categories",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('income', 'expense')", name="ledger_category_kind"
        ),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_table(
        "accounts",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("currency_code", sa.Text(), nullable=False),
        sa.Column("system_code", sa.Text(), nullable=True),
        sa.Column("archived_at", sa.Text(), nullable=True),
        sa.Column("created_at", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "(kind IN ('bank', 'cash', 'liability') AND system_code IS NULL) OR (kind IN ('income', 'expense', 'equity', 'interest_payable') AND system_code IS NOT NULL AND archived_at IS NULL)",
            name="ledger_account_kind",
        ),
        sa.ForeignKeyConstraint(
            ["currency_code"],
            ["currencies.code"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("id", "currency_code"),
        sa.UniqueConstraint("system_code", "currency_code"),
    )
    op.create_table(
        "financial_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("recorded_at", sa.Text(), nullable=False),
        sa.Column("posted_at", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("command", sa.Text(), nullable=False),
        sa.Column("reversal_of", sa.Integer(), nullable=True),
        sa.Column("replacement_of", sa.Integer(), nullable=True),
        sa.Column("refund_of", sa.Integer(), nullable=True),
        sa.CheckConstraint(
            "(status = 'draft' AND posted_at IS NULL) OR (status = 'posted' AND posted_at IS NOT NULL)",
            name="ledger_event_status",
        ),
        sa.CheckConstraint(
            "(type = 'reversal') = (reversal_of IS NOT NULL) AND (reversal_of IS NULL OR (reversal_of <> id AND replacement_of IS NULL)) AND (replacement_of IS NULL OR replacement_of <> id) AND (type = 'refund') = (refund_of IS NOT NULL) AND (refund_of IS NULL OR refund_of <> id)",
            name="ledger_event_links",
        ),
        sa.ForeignKeyConstraint(
            ["refund_of"],
            ["financial_events.id"],
        ),
        sa.ForeignKeyConstraint(
            ["replacement_of"],
            ["financial_events.id"],
        ),
        sa.ForeignKeyConstraint(
            ["reversal_of"],
            ["financial_events.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("replacement_of"),
        sa.UniqueConstraint("reversal_of"),
    )
    op.create_index(
        op.f("ix_financial_events_refund_of"),
        "financial_events",
        ["refund_of"],
        unique=False,
    )
    op.create_index(
        "ix_ledger_event_date",
        "financial_events",
        ["effective_date", "id"],
        unique=False,
    )
    op.create_index(
        "ix_ledger_event_type",
        "financial_events",
        ["type", "effective_date"],
        unique=False,
    )
    op.create_table(
        "journal_lines",
        sa.Column("event_id", sa.Integer(), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("account_id", sa.Text(), nullable=False),
        sa.Column("currency_code", sa.Text(), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("category_code", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "typeof(amount_minor) = 'integer' AND amount_minor <> 0 AND amount_minor BETWEEN -9223372036854775807 AND 9223372036854775807",
            name="ledger_line_amount",
        ),
        sa.CheckConstraint("line_no > 0", name="ledger_line_number"),
        sa.ForeignKeyConstraint(
            ["account_id", "currency_code"],
            ["accounts.id", "accounts.currency_code"],
        ),
        sa.ForeignKeyConstraint(
            ["category_code"],
            ["ledger_categories.code"],
        ),
        sa.ForeignKeyConstraint(
            ["currency_code"],
            ["currencies.code"],
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["financial_events.id"],
        ),
        sa.PrimaryKeyConstraint("event_id", "line_no"),
    )
    op.create_index(
        "ix_ledger_line_account",
        "journal_lines",
        ["account_id", "event_id"],
        unique=False,
    )
    op.create_table(
        "ledger_requests",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("resource", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )
    op.bulk_insert(
        sa.table(
            "currencies",
            sa.column("code", sa.Text()),
            sa.column("name", sa.Text()),
            sa.column("exponent", sa.Integer()),
        ),
        [
            {"code": "USD", "name": "Доллар США", "exponent": 2},
            {"code": "EUR", "name": "Евро", "exponent": 2},
            {"code": "RUB", "name": "Российский рубль", "exponent": 2},
            {"code": "UZS", "name": "Узбекский сум", "exponent": 2},
            {"code": "THB", "name": "Тайский бат", "exponent": 2},
            {"code": "VND", "name": "Вьетнамский донг", "exponent": 0},
        ],
    )
    op.bulk_insert(
        sa.table(
            "ledger_categories",
            sa.column("code", sa.Text()),
            sa.column("name", sa.Text()),
            sa.column("kind", sa.Text()),
        ),
        [
            {"code": "salary", "name": "Зарплата", "kind": "income"},
            {"code": "other", "name": "Прочие доходы", "kind": "income"},
            {"code": "food", "name": "Продукты и питание", "kind": "expense"},
            {"code": "housing", "name": "Жильё", "kind": "expense"},
            {"code": "transport", "name": "Транспорт", "kind": "expense"},
            {"code": "health", "name": "Здоровье", "kind": "expense"},
            {"code": "other_expense", "name": "Прочие расходы", "kind": "expense"},
            {"code": "fees", "name": "Комиссии", "kind": "expense"},
            {"code": "interest", "name": "Проценты по кредиту", "kind": "expense"},
            {"code": "tax", "name": "Удержанный налог", "kind": "expense"},
        ],
    )
    for sql in TRIGGERS.values():
        op.execute(sql)


TRIGGERS = {
    "ledger_new_event": """
        CREATE TRIGGER ledger_new_event BEFORE INSERT ON financial_events
        WHEN NEW.status <> 'draft'
        BEGIN SELECT RAISE(ABORT, 'new event must start as draft'); END
    """,
    "ledger_post_event": """
        CREATE TRIGGER ledger_post_event BEFORE UPDATE OF status ON financial_events
        WHEN NEW.status = 'posted' AND (
            (SELECT count(*) FROM journal_lines WHERE event_id = OLD.id) < 2
            OR EXISTS (
                SELECT 1 FROM journal_lines WHERE event_id = OLD.id
                GROUP BY currency_code HAVING money_is_balanced(amount_minor) = 0
            )
        )
        BEGIN SELECT RAISE(ABORT, 'unbalanced_currency'); END
    """,
    "ledger_keep_events": """
        CREATE TRIGGER ledger_keep_events BEFORE UPDATE ON financial_events
        WHEN OLD.status = 'posted'
        BEGIN SELECT RAISE(ABORT, 'posted event is immutable'); END
    """,
    "ledger_keep_event_history": """
        CREATE TRIGGER ledger_keep_event_history BEFORE DELETE ON financial_events
        WHEN OLD.status = 'posted'
        BEGIN SELECT RAISE(ABORT, 'posted event is immutable'); END
    """,
    "ledger_keep_lines": """
        CREATE TRIGGER ledger_keep_lines BEFORE UPDATE ON journal_lines
        WHEN EXISTS (SELECT 1 FROM financial_events
                    WHERE id IN (OLD.event_id, NEW.event_id) AND status = 'posted')
        BEGIN SELECT RAISE(ABORT, 'posted lines are immutable'); END
    """,
    "ledger_keep_line_history": """
        CREATE TRIGGER ledger_keep_line_history BEFORE DELETE ON journal_lines
        WHEN EXISTS (SELECT 1 FROM financial_events WHERE id = OLD.event_id AND status = 'posted')
        BEGIN SELECT RAISE(ABORT, 'posted lines are immutable'); END
    """,
    "ledger_keep_posted_lines": """
        CREATE TRIGGER ledger_keep_posted_lines BEFORE INSERT ON journal_lines
        WHEN EXISTS (SELECT 1 FROM financial_events WHERE id = NEW.event_id AND status = 'posted')
        BEGIN SELECT RAISE(ABORT, 'posted lines are immutable'); END
    """,
    "ledger_keep_currency_units": """
        CREATE TRIGGER ledger_keep_currency_units BEFORE UPDATE OF exponent ON currencies
        WHEN NEW.exponent <> OLD.exponent
            AND EXISTS (SELECT 1 FROM journal_lines WHERE currency_code = OLD.code)
        BEGIN SELECT RAISE(ABORT, 'referenced currency exponent is immutable'); END
    """,
    "ledger_keep_account_kind": """
        CREATE TRIGGER ledger_keep_account_kind BEFORE UPDATE OF kind, system_code ON accounts
        WHEN (NEW.kind <> OLD.kind OR NEW.system_code IS NOT OLD.system_code)
            AND EXISTS (SELECT 1 FROM journal_lines WHERE account_id = OLD.id)
        BEGIN SELECT RAISE(ABORT, 'referenced account kind is immutable'); END
    """,
}


def downgrade() -> None:
    # A downgrade would erase the append-only book. Preserve it for explicit recovery.
    raise RuntimeError("The financial ledger cannot be downgraded in place.")
