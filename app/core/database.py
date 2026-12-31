"""Connections to PostgreSQL and Redis, and a check that both work."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated

import redis.asyncio as redis
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import Depends
from sqlalchemy import Connection
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import PROJECT_ROOT, Settings, getSettings


class DatabaseSessionManager:
    """Owns the database connections and hands out sessions."""

    def __init__(self) -> None:
        """Start without a connection. The application calls open() when it starts."""
        self.engine: AsyncEngine | None = None
        self.sessionMaker: async_sessionmaker[AsyncSession] | None = None

    def open(self, settings: Settings) -> None:
        """Prepare the connection pool. The first query makes the first connection.

        Args:
            settings: The application settings.
        """
        self.engine = create_async_engine(
            settings.buildDatabaseUrl(),
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 5},
        )
        self.sessionMaker = async_sessionmaker(self.engine, expire_on_commit=False)

    async def close(self) -> None:
        """Close every database connection."""
        if self.engine is not None:
            await self.engine.dispose()
        self.engine = None
        self.sessionMaker = None

    @asynccontextmanager
    async def session(self) -> AsyncIterator[AsyncSession]:
        """Open a session. Save its changes at the end, or undo all of them after an error.

        Yields:
            An open database session.

        Raises:
            RuntimeError: If open() hasn't been called.
        """
        if self.sessionMaker is None:
            raise RuntimeError("The database session manager isn't open.")
        async with self.sessionMaker() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise


sessionManager = DatabaseSessionManager()


async def getDatabaseSession() -> AsyncIterator[AsyncSession]:
    """Give one request its own database session, for use as a FastAPI dependency.

    Yields:
        An open database session.
    """
    async with sessionManager.session() as session:
        yield session


# scope="function" saves the changes before the answer is sent. A caller therefore
# never gets a success message for something that couldn't be saved.
DatabaseSession = Annotated[AsyncSession, Depends(getDatabaseSession, scope="function")]


# lru_cache remembers the result, so there is only one Redis client.
@lru_cache(maxsize=1)
def openRedis() -> redis.Redis:
    """Open the shared Redis connection pool.

    Returns:
        A Redis client that returns text instead of bytes.
    """
    settings = getSettings()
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


async def closeRedis() -> None:
    """Close the shared Redis connections."""
    await openRedis().aclose()
    openRedis.cache_clear()


def readDatabaseVersion(connection: Connection) -> str | None:
    """Read which migration the database is at.

    Args:
        connection: An open database connection.

    Returns:
        The migration's ID, or None if no migration has run.
    """
    return MigrationContext.configure(connection).get_current_revision()


async def checkDatabase(database: AsyncSession) -> str:
    """Check that PostgreSQL answers and has the newest tables.

    Args:
        database: The database session.

    Returns:
        "ok" or a short description of the problem.
    """
    alembicConfig = Config(str(PROJECT_ROOT / "alembic.ini"))
    newestVersion = ScriptDirectory.from_config(alembicConfig).get_current_head()
    try:
        connection = await database.connection()
        # Alembic isn't async, so run_sync runs it for us.
        currentVersion = await connection.run_sync(readDatabaseVersion)
    except SQLAlchemyError:
        return "unreachable"
    if currentVersion != newestVersion:
        return "migration needed, run: alembic upgrade head"
    return "ok"


async def checkRedis() -> str:
    """Check that Redis answers.

    Returns:
        "ok" or a short description of the problem.
    """
    try:
        await openRedis().ping()
    except redis.RedisError:
        return "unreachable"
    return "ok"
