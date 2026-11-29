from alembic import context
from sqlalchemy import URL

from backend.config import Config
from backend.storage.database import make_engine, migration_connection
from backend.storage.preferences import metadata


def upgrade(connection):
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()


provided_connection = context.config.attributes.get("connection")
if provided_connection is not None:
    upgrade(provided_connection)
elif context.is_offline_mode():
    url = URL.create("sqlite", database=str(Config().database_path()))
    context.configure(url=url, target_metadata=metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = make_engine(Config())
    try:
        with migration_connection(engine) as connection:
            upgrade(connection)
    finally:
        engine.dispose()
