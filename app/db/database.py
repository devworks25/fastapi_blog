"""Database engine and session handling."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from ..core.config import loadSettings


class Base(DeclarativeBase):
    """Parent of every database model."""


@lru_cache(maxsize=1)
def openEngine() -> Engine:
    """Create the shared database engine on first use.

    Returns:
        The SQLAlchemy engine for the configured PostgreSQL database.
    """
    return create_engine(
        loadSettings().buildDatabaseUrl(), pool_pre_ping=True, connect_args={"connect_timeout": 5}
    )


def provideSession() -> Iterator[Session]:
    """Give one request its own database session, for use as a FastAPI dependency.

    Services commit their own work. Anything left uncommitted is rolled back
    when the session closes.

    Yields:
        An open database session.
    """
    with sessionmaker(bind=openEngine(), expire_on_commit=False)() as session:
        yield session
