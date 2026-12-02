import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config as AlembicConfig
from alembic.migration import MigrationContext
from alembic.util.exc import CommandError
from sqlalchemy import URL, create_engine, event
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import SQLAlchemyError

from backend.config import ROOT, Config
from backend.storage import fx as fx_schema
from backend.storage.analytics import ExactSum
from backend.storage.ledger import MoneyIsBalanced, metadata


class StorageSetupError(RuntimeError):
    """SQLite could not be opened or migrated without risking existing data."""


def make_engine(config: Config) -> Engine:
    try:
        target = config.database_path()
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == "posix":
            directory = target.parent.stat()
            if directory.st_uid != os.getuid() or directory.st_mode & 0o077:
                raise StorageSetupError(
                    "Use a data directory owned by your account with mode 0700."
                )
        try:
            target.touch(mode=0o600, exist_ok=False)
        except FileExistsError:
            pass
        file = target.lstat()
        if not stat.S_ISREG(file.st_mode):
            raise StorageSetupError("The settings database must be a regular file.")
        if os.name == "posix":
            if file.st_uid != os.getuid():
                raise StorageSetupError(
                    "The settings database must belong to your account."
                )
            if stat.S_IMODE(file.st_mode) != 0o600:
                target.chmod(0o600)
        engine = create_engine(URL.create("sqlite", database=str(target)))
        event.listen(engine, "connect", configure_sqlite)
        return engine
    except (OSError, ValueError):
        raise StorageSetupError(
            "Cannot open the settings database. Check the private data directory and its permissions."
        ) from None


def configure_sqlite(connection, _record):
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA recursive_triggers = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    connection.create_aggregate("money_is_balanced", 1, MoneyIsBalanced)
    connection.create_aggregate("exact_sum", 1, ExactSum)


@contextmanager
def immediate_transaction(engine: Engine) -> Iterator[Connection]:
    with engine.begin() as connection:
        # sqlite3's legacy driver does not start a transaction before DDL.
        # An immediate transaction also serializes first launches using the same file.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        yield connection


def migrate(engine: Engine) -> None:
    config = AlembicConfig()
    location = str(ROOT / "backend" / "migrations").replace("%", "%%")
    config.set_main_option("script_location", location)
    try:
        with immediate_transaction(engine) as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
            # User-owned tables outside the application schema are left alone.
            context = MigrationContext.configure(
                connection,
                opts={
                    "include_name": lambda name, kind, _: (
                        kind != "table" or name in fx_schema.metadata.tables
                    ),
                },
            )
            if compare_metadata(context, metadata):
                raise StorageSetupError(
                    "The settings schema does not match its migration history. "
                    "Keep the database for manual recovery."
                )
    except (CommandError, SQLAlchemyError) as error:
        raise StorageSetupError(
            f"Settings migration failed ({type(error).__name__}). "
            "Keep the database and check its migration history before retrying."
        ) from None
