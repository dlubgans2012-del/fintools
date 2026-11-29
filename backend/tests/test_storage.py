from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import inspect, text

from backend.api.schemas import Preferences, PreferencesUpdate
from backend.config import ROOT, Config
from backend.storage.database import make_engine, migrate
from backend.storage.preferences import read_preferences, update_preferences


def test_migrations_and_persistence(tmp_path: Path):
    config = Config(data_dir=tmp_path / "atlas # данные")
    engine = make_engine(config)
    try:
        migrate(engine)
        assert read_preferences(engine) == Preferences()
        update_preferences(
            engine, PreferencesUpdate(theme="light", sidebar_collapsed=True)
        )
    finally:
        engine.dispose()

    restarted = make_engine(config)
    try:
        migrate(restarted)
        values = read_preferences(restarted)
        assert values.theme == "light" and values.sidebar_collapsed
        assert values.capital_period == "1y"
        assert inspect(restarted).get_table_names() == [
            "alembic_version",
            "preferences",
        ]
        with restarted.connect() as connection:
            assert (
                connection.execute(text("PRAGMA integrity_check")).scalar_one() == "ok"
            )
    finally:
        restarted.dispose()
    assert config.database_path().is_file()


def test_disjoint_patches_preserve_both_fields(tmp_path: Path):
    engine = make_engine(Config(data_dir=tmp_path))
    try:
        migrate(engine)
        patches = [
            PreferencesUpdate(theme="light"),
            PreferencesUpdate(capital_period="6m"),
        ]
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda patch: update_preferences(engine, patch), patches))
        values = read_preferences(engine)
        assert values.theme == "light" and values.capital_period == "6m"
    finally:
        engine.dispose()


def test_alembic_metadata_matches_database(tmp_path: Path):
    engine = make_engine(Config(data_dir=tmp_path))
    try:
        migrate(engine)
        config = AlembicConfig(str(ROOT / "backend" / "alembic.ini"))
        with engine.connect() as connection:
            config.attributes["connection"] = connection
            command.check(config)
    finally:
        engine.dispose()


def test_path_rejects_storage_inside_checkout():
    with pytest.raises(ValueError, match="outside the repository"):
        Config(data_dir=ROOT / "data").database_path()
