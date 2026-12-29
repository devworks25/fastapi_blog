"""Database queries for comments."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.model.models import Comment


def listVisibleComments(database: Session, postId: int) -> list[Comment]:
    """List the comments readers can see on a post, oldest first.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The visible comments with their accounts.
    """
    query = (
        select(Comment)
        .where(Comment.post_id == postId, Comment.is_hidden.is_(False))
        .order_by(Comment.created_at, Comment.id)
    )
    return list(database.scalars(query).all())


def listAllComments(database: Session, offset: int, limit: int) -> tuple[list[Comment], int]:
    """Read one page of all comments for moderation, newest first.

    Args:
        database: The database session.
        offset: How many comments to skip.
        limit: How many comments to return.

    Returns:
        The comments with their posts, and the total number.
    """
    total = database.scalar(select(func.count(Comment.id))) or 0
    query = (
        select(Comment)
        .options(joinedload(Comment.post))
        .order_by(Comment.created_at.desc(), Comment.id.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(database.scalars(query).all()), total


def findComment(database: Session, commentId: int) -> Comment | None:
    """Find a comment by its ID.

    Args:
        database: The database session.
        commentId: The comment ID.

    Returns:
        The comment, or None.
    """
    return database.get(Comment, commentId)
