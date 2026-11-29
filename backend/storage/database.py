from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine

from backend.config import ROOT, Config


def make_engine(config: Config) -> Engine:
    target = config.database_path()
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    return create_engine(URL.create("sqlite", database=str(target)))


def migrate(engine: Engine) -> None:
    config = AlembicConfig()
    config.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
