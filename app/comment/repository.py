"""Database queries for comments."""

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.comment.models import Comment
from app.core.repository import BaseRepository


class CommentRepository(BaseRepository[Comment]):
    """Reads and writes comments."""

    def __init__(self, session: AsyncSession) -> None:
        """Connect the repository to a session.

        Args:
            session: The database session.
        """
        super().__init__(Comment, session)

    async def getVisibleComments(self, postId: int) -> list[Comment]:
        """List the comments readers can see on a post, oldest first.

        Args:
            postId: The post ID.

        Returns:
            The visible comments with their accounts.
        """
        query = (
            select(Comment)
            .where(Comment.post_id == postId, Comment.is_hidden.is_(False))
            .order_by(Comment.created_at, Comment.id)
        )
        comments = await self.session.scalars(query)
        return list(comments.all())

    def buildModerationQuery(self, isHidden: bool | None) -> Select[tuple[Comment]]:
        """Build the query for the comments that administrators see, newest first.

        Args:
            isHidden: Only hidden or only visible comments, or None for all.

        Returns:
            The sorted query, for getPage and count.
        """
        query = select(Comment)
        if isHidden is not None:
            query = query.where(Comment.is_hidden.is_(isHidden))
        return query.order_by(Comment.created_at.desc(), Comment.id.desc())
