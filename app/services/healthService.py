"""Checks whether the blog can do its work."""

import redis
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..core.config import PROJECT_ROOT
from ..core.connections import openRedis


def checkHealth(database: Session) -> dict[str, str]:
    """Check the database, its migrations and Redis.

    Args:
        database: The database session.

    Returns:
        "ok" or a short problem for each part.
    """
    report = {"database": "ok", "redis": "ok"}
    try:
        current = MigrationContext.configure(database.connection()).get_current_revision()
        latest = ScriptDirectory.from_config(Config(str(PROJECT_ROOT / "alembic.ini"))).get_current_head()
        if current != latest:
            report["database"] = "migration needed, run: alembic upgrade head"
    except SQLAlchemyError:
        report["database"] = "unreachable"
    try:
        openRedis().ping()
    except redis.RedisError:
        report["redis"] = "unreachable"
    return report
