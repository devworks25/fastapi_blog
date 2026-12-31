"""Database work that every repository shares."""

from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.models import Base


# "Model" stands for any model class, so one class works for posts, comments, tags and accounts.
class BaseRepository[Model: Base]:
    """Reads and writes the rows of one table.

    Repositories never commit. The session saves everything at the end of the request.
    """

    def __init__(self, model: type[Model], session: AsyncSession) -> None:
        """Connect the repository to a table and a session.

        Args:
            model: The model of the table, for example Post.
            session: The database session.
        """
        self.model = model
        self.session = session

    async def getById(self, itemId: int) -> Model | None:
        """Find one row by its ID.

        Args:
            itemId: The ID.

        Returns:
            The row as a model object, or None.
        """
        return await self.session.get(self.model, itemId)

    async def getPage(self, query: Select[tuple[Model]], offset: int, limit: int) -> list[Model]:
        """Read one page of a longer list.

        Args:
            query: The query for the whole list, already sorted.
            offset: How many rows to skip.
            limit: How many rows to return.

        Returns:
            The rows of the page.
        """
        rows = await self.session.scalars(query.offset(offset).limit(limit))
        return list(rows.all())

    async def count(self, query: Select[tuple[Model]]) -> int:
        """Count every row that a query finds.

        Args:
            query: The query for the whole list.

        Returns:
            The number of rows.
        """
        allRows = query.order_by(None).subquery()
        return await self.session.scalar(select(func.count()).select_from(allRows)) or 0

    async def create(self, **values: Any) -> Model:
        """Add a new row.

        Args:
            **values: The value of each column.

        Returns:
            The new row with its ID and dates.

        Raises:
            sqlalchemy.exc.IntegrityError: If the row breaks a database rule.
        """
        item = self.model(**values)
        self.session.add(item)
        await self.session.flush()
        await self.session.refresh(item)
        return item

    async def update(self, item: Model, **values: Any) -> Model:
        """Change a row.

        Args:
            item: The row to change.
            **values: The columns to change and their new values.

        Returns:
            The changed row.

        Raises:
            sqlalchemy.exc.IntegrityError: If the change breaks a database rule.
        """
        for columnName, value in values.items():
            setattr(item, columnName, value)
        await self.session.flush()
        await self.session.refresh(item)
        return item

    async def delete(self, item: Model) -> None:
        """Delete a row.

        Args:
            item: The row to delete.
        """
        await self.session.delete(item)
        await self.session.flush()
