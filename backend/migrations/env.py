from alembic import context

from backend.config import Config
from backend.storage.database import make_engine
from backend.storage.preferences import metadata


def upgrade(connection):
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()


provided_connection = context.config.attributes.get("connection")
if provided_connection is not None:
    upgrade(provided_connection)
else:
    engine = make_engine(Config())
    try:
        if context.is_offline_mode():
            context.configure(
                url=engine.url, target_metadata=metadata, literal_binds=True
            )
            with context.begin_transaction():
                context.run_migrations()
        else:
            with engine.begin() as connection:
                upgrade(connection)
    finally:
        engine.dispose()
