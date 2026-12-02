from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import inspect, text

from backend.api.schemas import Preferences, PreferencesUpdate
from backend.config import ROOT, Config
from backend.storage.database import immediate_transaction, make_engine, migrate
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
            "accounts",
            "alembic_version",
            "currencies",
            "financial_events",
            "fx_downloads",
            "fx_observations",
            "fx_provider_responses",
            "fx_settings_versions",
            "fx_sources",
            "journal_lines",
            "ledger_categories",
            "ledger_requests",
            "monthly_budgets",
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


def test_interrupted_migration_rolls_back_and_app_restarts(tmp_path, monkeypatch):
    import asyncio

    import httpx
    from alembic import op

    from backend.main import create_app

    config = Config(data_dir=tmp_path)
    app = create_app(config, frontend_dir=tmp_path)

    def interrupted(*_args, **_kwargs):
        raise RuntimeError("simulated failure after creating the preferences table")

    async def exercise():
        with monkeypatch.context() as patched:
            patched.setattr(op, "bulk_insert", interrupted)
            with pytest.raises(RuntimeError, match="simulated failure"):
                async with app.router.lifespan_context(app):
                    pytest.fail("The app started despite the interrupted migration")
        engine = make_engine(config)
        try:
            assert inspect(engine).get_table_names() == []
        finally:
            engine.dispose()
        async with (
            app.router.lifespan_context(app),
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://localhost"
            ) as client,
        ):
            assert (await client.get("/api/v1/health")).json() == {"status": "ok"}
            assert (
                await client.get("/api/v1/settings")
            ).json() == Preferences().model_dump()

    asyncio.run(exercise())


@pytest.mark.parametrize("retain_settings", [False, True])
def test_recovers_legacy_partial_migration_without_discarding_data(
    tmp_path, retain_settings
):
    config = Config(data_dir=tmp_path)
    engine = make_engine(config)
    try:
        alembic_config = AlembicConfig(str(ROOT / "backend" / "alembic.ini"))
        with immediate_transaction(engine) as connection:
            alembic_config.attributes["connection"] = connection
            command.upgrade(alembic_config, "0001_preferences")
        update_preferences(
            engine, PreferencesUpdate(theme="light", capital_period="6m")
        )
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM alembic_version"))
            connection.execute(text("CREATE TABLE retained_data (value TEXT)"))
            connection.execute(text("INSERT INTO retained_data VALUES ('synthetic')"))
            if not retain_settings:
                connection.execute(text("DELETE FROM preferences"))
        migrate(engine)
        migrate(engine)
        values = read_preferences(engine)
        assert values.theme == ("light" if retain_settings else "dark")
        assert values.capital_period == ("6m" if retain_settings else "1y")
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT value FROM retained_data")).scalar_one()
                == "synthetic"
            )
            assert (
                connection.execute(
                    text("SELECT version_num FROM alembic_version")
                ).scalar_one()
                == "0006_fx_provider_snapshots"
            )
    finally:
        engine.dispose()


@pytest.mark.parametrize("versioned", [False, True])
def test_refuses_unknown_settings_schema_and_keeps_the_file(tmp_path, versioned):
    from backend.storage.database import StorageSetupError

    config = Config(data_dir=tmp_path)
    engine = make_engine(config)
    try:
        if versioned:
            migrate(engine)
            with engine.begin() as connection:
                connection.execute(
                    text("ALTER TABLE preferences RENAME TO old_preferences")
                )
        with engine.begin() as connection:
            connection.execute(text("CREATE TABLE preferences (value TEXT)"))
            connection.execute(text("INSERT INTO preferences VALUES ('synthetic')"))
        with pytest.raises(StorageSetupError, match="schema"):
            migrate(engine)
        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT value FROM preferences")).scalar_one()
                == "synthetic"
            )
        assert config.database_path().is_file()
    finally:
        engine.dispose()


def test_first_migration_is_serialized_across_connections(tmp_path):
    from threading import Barrier

    barrier = Barrier(2)
    config = Config(data_dir=tmp_path)

    def start():
        engine = make_engine(config)
        try:
            barrier.wait(timeout=10)
            migrate(engine)
            return read_preferences(engine)
        finally:
            engine.dispose()

    with ThreadPoolExecutor(max_workers=2) as pool:
        starts = [pool.submit(start) for _ in range(2)]
        assert [future.result() for future in starts] == [Preferences(), Preferences()]


def test_private_file_and_directory_modes_on_posix(tmp_path):
    import os
    import stat

    from backend.storage.database import StorageSetupError

    if os.name != "posix":
        pytest.skip("POSIX permission bits are not Windows ACLs")
    config = Config(data_dir=tmp_path / "private")
    engine = make_engine(config)
    engine.dispose()
    assert stat.S_IMODE(config.data_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(config.database_path().stat().st_mode) == 0o600

    config.database_path().chmod(0o644)
    engine = make_engine(config)
    engine.dispose()
    assert stat.S_IMODE(config.database_path().stat().st_mode) == 0o600

    config.data_dir.chmod(0o755)
    with pytest.raises(StorageSetupError, match="0700"):
        make_engine(config)
    assert config.database_path().is_file()


def test_first_migration_recovers_after_process_exit(tmp_path):
    import subprocess
    import sys

    stopped = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import os
import sys
from pathlib import Path
from unittest.mock import patch
from backend.config import Config
from backend.storage.database import immediate_transaction, make_engine, migrate

with patch("alembic.op.bulk_insert", side_effect=lambda *a, **kw: os._exit(7)):
    migrate(make_engine(Config(data_dir=Path(sys.argv[1]))))
""",
            str(tmp_path),
        ],
        cwd=ROOT,
        capture_output=True,
        check=False,
        timeout=10,
    )
    assert stopped.returncode == 7, stopped.stderr.decode(errors="replace")
    engine = make_engine(Config(data_dir=tmp_path))
    try:
        assert inspect(engine).get_table_names() == []
        migrate(engine)
        assert read_preferences(engine) == Preferences()
    finally:
        engine.dispose()
