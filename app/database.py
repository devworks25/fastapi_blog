"""Connections to PostgreSQL and Redis, and a check that both work."""

from collections.abc import Iterator
from functools import lru_cache

import redis
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session

from app.config import PROJECT_ROOT, loadSettings


class Base(DeclarativeBase):
    """Parent of every database model."""


# lru_cache remembers the result, so there is only one engine.
@lru_cache(maxsize=1)
def openEngine() -> Engine:
    """Create the shared database engine on first use.

    Returns:
        The SQLAlchemy engine for the configured PostgreSQL database.
    """
    return create_engine(
        loadSettings().buildDatabaseUrl(), pool_pre_ping=True, connect_args={"connect_timeout": 5}
    )


def provideDatabaseSession() -> Iterator[Session]:
    """Give one request its own database session, for use as a FastAPI dependency.

    Services commit their own work. Anything left uncommitted is rolled back
    when the session closes.

    Yields:
        An open database session.
    """
    with Session(openEngine(), expire_on_commit=False) as session:
        yield session


@lru_cache(maxsize=1)
def openRedis() -> redis.Redis:
    """Open the shared Redis connection pool.

    Returns:
        A Redis client that returns text instead of bytes.
    """
    settings = loadSettings()
    if settings.redis_url is not None:
        return redis.Redis.from_url(
            settings.redis_url.get_secret_value(),
            decode_responses=True,
            socket_connect_timeout=5,
            socket_timeout=5,
        )
    return redis.Redis(
        host=settings.redis_host,
        port=settings.redis_port,
        password=settings.redis_password.get_secret_value() or None,
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )


def checkDatabase(database: Session) -> str:
    """Check that PostgreSQL answers and has the newest tables.

    Args:
        database: The database session.

    Returns:
        "ok" or a short description of the problem.
    """
    alembicConfig = Config(str(PROJECT_ROOT / "alembic.ini"))
    newestVersion = ScriptDirectory.from_config(alembicConfig).get_current_head()
    try:
        migrationContext = MigrationContext.configure(database.connection())
        currentVersion = migrationContext.get_current_revision()
    except SQLAlchemyError:
        return "unreachable"
    if currentVersion != newestVersion:
        return "migration needed, run: alembic upgrade head"
    return "ok"


def checkRedis() -> str:
    """Check that Redis answers.

    Returns:
        "ok" or a short description of the problem.
    """
    try:
        openRedis().ping()
    except redis.RedisError:
        return "unreachable"
    return "ok"
