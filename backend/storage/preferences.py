from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Integer,
    MetaData,
    String,
    Table,
    select,
    update,
)
from sqlalchemy.engine import Engine

from backend.api.schemas import Preferences, PreferencesUpdate

metadata = MetaData()
preferences = Table(
    "preferences",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("theme", String, nullable=False),
    Column("sidebar_collapsed", Boolean, nullable=False),
    Column("capital_period", String, nullable=False),
    Column("allocation_view", String, nullable=False),
    Column("passive_view", String, nullable=False),
    Column("cash_flow_view", String, nullable=False),
    CheckConstraint("id = 1", name="preferences_singleton"),
)

fields = [column for column in preferences.c if column is not preferences.c.id]


def read_preferences(engine: Engine) -> Preferences:
    with engine.connect() as connection:
        row = (
            connection.execute(select(*fields).where(preferences.c.id == 1))
            .mappings()
            .one()
        )
        return Preferences.model_validate(dict(row))


def update_preferences(engine: Engine, patch: PreferencesUpdate) -> Preferences:
    statement = (
        update(preferences)
        .where(preferences.c.id == 1)
        .values(**patch.model_dump(exclude_unset=True))
        .returning(*fields)
    )
    with engine.begin() as connection:
        row = connection.execute(statement).mappings().one()
        return Preferences.model_validate(dict(row))
