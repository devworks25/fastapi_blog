"""Alembic entry point. It takes the database address from the application settings."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from app.core.config import loadSettings
from app.db import models
from app.db.database import Base

if context.config.config_file_name and context.config.attributes.get("configureLogging", True):
    fileConfig(context.config.config_file_name, disable_existing_loggers=False)

targetMetadata = Base.metadata
assert models.Post.metadata is targetMetadata


def migrateOffline() -> None:
    """Print the migration SQL without connecting to a database."""
    context.configure(
        url=loadSettings().buildDatabaseUrl(), target_metadata=targetMetadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()


def migrateOnline() -> None:
    """Connect to the configured database and run the migrations.

    Raises:
        sqlalchemy.exc.SQLAlchemyError: If the database refuses a change. The
            whole migration is then rolled back.
    """
    engine = create_engine(loadSettings().buildDatabaseUrl())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=targetMetadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    migrateOffline()
else:
    migrateOnline()
