"""Rules for writing, deleting and moderating comments."""

from sqlalchemy.orm import Session

from app.exceptions import NotAllowedError, NotFoundError
from app.models import Account, Comment
from app.repositories import comment_repo
from app.repositories.base import findById
from app.schemas.comment import CommentInput
from app.services.post_service import fetchPublishedPost


def fetchVisibleComments(database: Session, slug: str) -> list[Comment]:
    """List the comments readers can see on a published post.

    Args:
        database: The database session.
        slug: The post's web address part.

    Returns:
        The comments, oldest first.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    post = fetchPublishedPost(database, slug)
    return comment_repo.listVisibleComments(database, post.id)


def fetchAllComments(database: Session, page: int, pageSize: int) -> tuple[list[Comment], int]:
    """Read one page of all comments for moderation.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        pageSize: Comments per page.

    Returns:
        The comments, newest first, and the total number.
    """
    commentsToSkip = (page - 1) * pageSize
    return comment_repo.listAllComments(database, commentsToSkip, pageSize)


def addComment(database: Session, account: Account, slug: str, commentInput: CommentInput) -> Comment:
    """Add a comment to a published post.

    Args:
        database: The database session.
        account: The signed-in blog user.
        slug: The post's web address part.
        commentInput: The comment text.

    Returns:
        The stored comment.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    post = fetchPublishedPost(database, slug)
    comment = Comment(post_id=post.id, account_id=account.id, body=commentInput.body)
    database.add(comment)
    database.commit()
    database.refresh(comment)
    return comment


def deleteOwnComment(database: Session, account: Account, commentId: int) -> None:
    """Delete a comment that the person wrote.

    Args:
        database: The database session.
        account: The signed-in blog user.
        commentId: The comment ID.

    Raises:
        NotFoundError: If there is no such comment.
        NotAllowedError: If someone else wrote it.
    """
    comment = fetchComment(database, commentId)
    if comment.account_id != account.id:
        raise NotAllowedError("You can only delete your own comments.")
    database.delete(comment)
    database.commit()


def setCommentHidden(database: Session, commentId: int, isHidden: bool) -> Comment:
    """Hide a comment from readers, or show it again.

    Args:
        database: The database session.
        commentId: The comment ID.
        isHidden: True to hide, False to show.

    Returns:
        The changed comment.

    Raises:
        NotFoundError: If there is no such comment.
    """
    comment = fetchComment(database, commentId)
    comment.is_hidden = isHidden
    database.commit()
    return comment


def fetchComment(database: Session, commentId: int) -> Comment:
    """Find a comment that must exist.

    Args:
        database: The database session.
        commentId: The comment ID.

    Returns:
        The comment.

    Raises:
        NotFoundError: If there is no such comment.
    """
    comment = findById(database, Comment, commentId)
    if comment is None:
        raise NotFoundError("This comment doesn't exist.")
    return comment
