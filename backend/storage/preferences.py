from pydantic import ValidationError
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
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.engine import Engine
from sqlalchemy.exc import NoResultFound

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


class InvalidStoredPreferences(RuntimeError):
    """The settings row cannot be read without an explicit reset."""


def validated_preferences(row) -> Preferences:
    try:
        return Preferences.model_validate(dict(row))
    except ValidationError:
        raise InvalidStoredPreferences("Invalid values in settings") from None


def require_row(result):
    try:
        return result.mappings().one()
    except NoResultFound:
        raise InvalidStoredPreferences("Settings row is missing") from None


def read_preferences(engine: Engine) -> Preferences:
    with engine.connect() as connection:
        result = connection.execute(select(*fields).where(preferences.c.id == 1))
        return validated_preferences(require_row(result))


def update_preferences(engine: Engine, patch: PreferencesUpdate) -> Preferences:
    statement = (
        update(preferences)
        .where(preferences.c.id == 1)
        .values(**patch.model_dump(exclude_unset=True))
        .returning(*fields)
    )
    with engine.begin() as connection:
        return validated_preferences(require_row(connection.execute(statement)))


def reset_preferences(engine: Engine) -> Preferences:
    defaults = Preferences().model_dump(exclude={"base_currency"})
    statement = (
        insert(preferences)
        .values(id=1, **defaults)
        .on_conflict_do_update(index_elements=[preferences.c.id], set_=defaults)
        .returning(*fields)
    )
    with engine.begin() as connection:
        return validated_preferences(require_row(connection.execute(statement)))
