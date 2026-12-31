"""Alembic entry point. It takes the database address from the application settings."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from app.account import models as accountModels  # noqa: F401
from app.comment import models as commentModels  # noqa: F401
from app.core.config import getSettings
from app.core.models import Base
from app.post import models as postModels  # noqa: F401

if context.config.config_file_name and context.config.attributes.get("configureLogging", True):
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

# Base only knows the tables whose models are imported above. A new subject with a table needs a line there.
targetMetadata = Base.metadata


def migrateOffline() -> None:
    """Print the migration SQL without connecting to a database."""
    context.configure(
        url=getSettings().buildDatabaseUrl(), target_metadata=targetMetadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()


def migrateOnline() -> None:
    """Connect to the configured database and run the migrations.

    Raises:
        sqlalchemy.exc.SQLAlchemyError: If the database refuses a change. The
            whole migration is then rolled back.
    """
    engine = create_engine(getSettings().buildDatabaseUrl())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=targetMetadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    migrateOffline()
else:
    migrateOnline()
