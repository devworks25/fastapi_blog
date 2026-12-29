"""Database queries that work for every table."""

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.models import Base


# "Model" stands for any model class, so one function works for posts, comments and accounts.
def findById[Model: Base](database: Session, modelClass: type[Model], itemId: int) -> Model | None:
    """Find one row by its ID.

    Args:
        database: The database session.
        modelClass: The model of the table, for example Post.
        itemId: The ID.

    Returns:
        The row as a model object, or None.
    """
    return database.get(modelClass, itemId)


def readPage[Model: Base](
    database: Session, query: Select[tuple[Model]], offset: int, limit: int
) -> tuple[list[Model], int]:
    """Read one page of a longer list.

    Args:
        database: The database session.
        query: The query for the whole list, already sorted.
        offset: How many rows to skip.
        limit: How many rows to return.

    Returns:
        The rows of the page and the total number of rows.
    """
    total = database.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
    rows = database.scalars(query.offset(offset).limit(limit)).all()
    return list(rows), total
