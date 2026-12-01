"""Planning data and exact aggregation for the existing journal."""

from sqlalchemy import CheckConstraint, Column, ForeignKey, Index, Table, Text

from backend.services.money import MAX_MINOR, MoneyMinor
from backend.storage.ledger import events, journal_lines
from backend.storage.preferences import metadata

# The empty key represents a monthly total. Category rows always carry a reference.
budgets = Table(
    "monthly_budgets",
    metadata,
    Column("month", Text, primary_key=True),
    Column("currency_code", Text, ForeignKey("currencies.code"), primary_key=True),
    Column("scope", Text, primary_key=True),
    Column("category_code", Text, ForeignKey("ledger_categories.code")),
    Column("amount_minor", MoneyMinor(), nullable=False),
    CheckConstraint(
        "(scope = '' AND category_code IS NULL) OR "
        "(scope <> '' AND category_code IS NOT NULL AND scope = category_code)",
        name="monthly_budget_scope",
    ),
    CheckConstraint(
        f"typeof(amount_minor) = 'integer' AND amount_minor BETWEEN 0 AND {MAX_MINOR}",
        name="monthly_budget_amount",
    ),
)

Index("ix_analytics_posted_date", events.c.status, events.c.effective_date, events.c.id)
Index(
    "ix_analytics_line_category",
    journal_lines.c.category_code,
    journal_lines.c.event_id,
)


class ExactSum:
    """Return a text sum to avoid SQLite's signed-64-bit aggregate limit."""

    def __init__(self):
        self.total = 0

    def step(self, amount):
        self.total += amount

    def finalize(self):
        return str(self.total)
