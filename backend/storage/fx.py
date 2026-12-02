"""Immutable rate observations and reporting policy for the synthetic book."""

from sqlalchemy import (
    CheckConstraint,
    Column,
    Date,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Table,
    Text,
)

from backend.services.money import DecimalText
from backend.storage.preferences import metadata

sources = Table(
    "fx_sources",
    metadata,
    Column("id", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("url", Text),
)
observations = Table(
    "fx_observations",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("source_id", Text, ForeignKey("fx_sources.id"), nullable=False),
    Column("dataset_key", Text, nullable=False),
    Column("from_currency", Text, ForeignKey("currencies.code"), nullable=False),
    Column("to_currency", Text, ForeignKey("currencies.code"), nullable=False),
    Column("rate_date", Date, nullable=False),
    Column("rate", DecimalText(), nullable=False),
    Column("source_rate", DecimalText(), nullable=False),
    Column("source_unit", DecimalText(), nullable=False),
    Column("quote_type", Text, nullable=False),
    Column("quality", Text, nullable=False),
    Column("source_label", Text, nullable=False),
    Column("source_timezone", Text),
    Column("retrieved_at", Text, nullable=False),
    Column("published_at", Text),
    Column("recorded_at", Text, nullable=False),
    Column("manual_reason", Text),
    Column("supersedes_id", Integer, ForeignKey("fx_observations.id"), unique=True),
    Column("payload_hash", Text, nullable=False),
    CheckConstraint("from_currency <> to_currency", name="fx_distinct_currencies"),
    CheckConstraint("quote_type IN ('manual', 'reference')", name="fx_quote_type"),
    CheckConstraint(
        "quality IN ('user_provided', 'source_validated')", name="fx_quote_quality"
    ),
    Index(
        "ix_fx_pair_date", "from_currency", "to_currency", "rate_date", "recorded_at"
    ),
    Index("ix_fx_snapshot", "source_id", "dataset_key", "rate_date", "id"),
)
settings = Table(
    "fx_settings_versions",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("base_currency", Text, ForeignKey("currencies.code"), nullable=False),
    Column("max_age_days", Integer, nullable=False),
    Column("provider", Text, ForeignKey("fx_sources.id"), nullable=False),
    Column("allow_downloads", Integer, nullable=False),
    Column("recorded_at", Text, nullable=False),
    CheckConstraint("max_age_days BETWEEN 0 AND 90", name="fx_max_age_days"),
    CheckConstraint("allow_downloads IN (0, 1)", name="fx_download_opt_in"),
)
downloads = Table(
    "fx_downloads",
    metadata,
    Column("source_id", Text, ForeignKey("fx_sources.id"), primary_key=True),
    Column("requested_date", Date, primary_key=True),
    Column("started_at", Text, nullable=False),
    Column("completed_at", Text),
)
provider_responses = Table(
    "fx_provider_responses",
    metadata,
    Column("source_id", Text, ForeignKey("fx_sources.id"), primary_key=True),
    Column("payload_hash", Text, primary_key=True),
    Column("body", LargeBinary, nullable=False),
    Column("first_retrieved_at", Text, nullable=False),
    Column("adapter_version", Text, nullable=False),
)
