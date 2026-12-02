"""SQLite tables for the single synthetic ledger."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
)

from backend.services.money import MAX_MINOR, MoneyMinor
from backend.storage.preferences import metadata

currencies = Table(
    "currencies",
    metadata,
    Column("code", Text, primary_key=True, nullable=False),
    Column("name", Text, nullable=False),
    Column("exponent", Integer, nullable=False),
    Column("symbol", Text, nullable=False, server_default=""),
    Column("active", Integer, nullable=False, server_default="1"),
    CheckConstraint("length(code) = 3 AND code = upper(code)", name="currency_code"),
    CheckConstraint(
        "typeof(exponent) = 'integer' AND exponent BETWEEN 0 AND 18",
        name="currency_exponent",
    ),
)

categories = Table(
    "ledger_categories",
    metadata,
    Column("code", Text, primary_key=True, nullable=False),
    Column("name", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("parent_code", Text, ForeignKey("ledger_categories.code")),
    Column("income_source", Text),
    Column("archived_at", Text),
    CheckConstraint("kind IN ('income', 'expense')", name="ledger_category_kind"),
)

accounts = Table(
    "accounts",
    metadata,
    Column("id", Text, primary_key=True, nullable=False),
    Column("name", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("currency_code", Text, ForeignKey("currencies.code"), nullable=False),
    Column("system_code", Text),
    Column("archived_at", Text),
    Column("opening_zero_confirmed_on", Date),
    Column("opening_zero_recorded_at", Text),
    Column("created_at", Text, nullable=False),
    CheckConstraint(
        "(kind IN ('bank', 'cash', 'liability') AND system_code IS NULL) OR "
        "(kind IN ('income', 'expense', 'equity', 'interest_payable') AND system_code IS NOT NULL AND archived_at IS NULL)",
        name="ledger_account_kind",
    ),
    UniqueConstraint("system_code", "currency_code"),
    UniqueConstraint("id", "currency_code"),
)

events = Table(
    "financial_events",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("type", Text, nullable=False),
    Column("status", Text, nullable=False),
    Column("effective_date", Date, nullable=False),
    Column("recorded_at", Text, nullable=False),
    Column("posted_at", Text),
    Column("description", Text),
    Column("correction_reason", Text),
    Column("command", Text, nullable=False),
    Column("reversal_of", Integer, ForeignKey("financial_events.id"), unique=True),
    Column("replacement_of", Integer, ForeignKey("financial_events.id"), unique=True),
    Column("refund_of", Integer, ForeignKey("financial_events.id"), index=True),
    CheckConstraint(
        "(status = 'draft' AND posted_at IS NULL) OR (status = 'posted' AND posted_at IS NOT NULL)",
        name="ledger_event_status",
    ),
    CheckConstraint(
        "(type = 'reversal') = (reversal_of IS NOT NULL) AND "
        "(reversal_of IS NULL OR (reversal_of <> id AND replacement_of IS NULL)) AND "
        "(replacement_of IS NULL OR replacement_of <> id) AND "
        "(type = 'refund') = (refund_of IS NOT NULL) AND "
        "(refund_of IS NULL OR refund_of <> id)",
        name="ledger_event_links",
    ),
    Index("ix_ledger_event_date", "effective_date", "id"),
    Index("ix_ledger_event_type", "type", "effective_date"),
)

journal_lines = Table(
    "journal_lines",
    metadata,
    Column("event_id", Integer, ForeignKey("financial_events.id"), primary_key=True),
    Column("line_no", Integer, primary_key=True),
    Column("account_id", Text, nullable=False),
    Column("currency_code", Text, ForeignKey("currencies.code"), nullable=False),
    Column("amount_minor", MoneyMinor(), nullable=False),
    Column("role", Text, nullable=False),
    Column("category_code", Text, ForeignKey("ledger_categories.code")),
    ForeignKeyConstraint(
        ["account_id", "currency_code"], ["accounts.id", "accounts.currency_code"]
    ),
    CheckConstraint(
        f"typeof(amount_minor) = 'integer' AND amount_minor <> 0 AND amount_minor BETWEEN {-MAX_MINOR} AND {MAX_MINOR}",
        name="ledger_line_amount",
    ),
    CheckConstraint("line_no > 0", name="ledger_line_number"),
    Index("ix_ledger_line_account", "account_id", "event_id"),
)

requests = Table(
    "ledger_requests",
    metadata,
    Column("key", Text, primary_key=True, nullable=False),
    Column("fingerprint", Text, nullable=False),
    Column("resource", Text, nullable=False),
)

LEDGER_TABLES = (currencies, categories, accounts, events, journal_lines, requests)


class MoneyIsBalanced:
    """SQLite aggregate returning a flag, so Python's sum never crosses as int64."""

    def __init__(self):
        self.total = 0

    def step(self, amount):
        self.total += amount

    def finalize(self):
        return int(self.total == 0)
