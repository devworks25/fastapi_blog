"""Rules for writing, deleting and moderating comments."""

from sqlalchemy.orm import Session

from ..core.errors import NotAllowedError, NotFoundError
from ..db.models import Account, Comment
from ..repositories import commentRepository
from .postService import fetchPublishedPost
from .schemas import CommentInput, PageOf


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
    return commentRepository.listVisibleComments(database, fetchPublishedPost(database, slug).id)


def fetchAccountComments(database: Session, account: Account) -> list[Comment]:
    """List a person's own latest comments.

    Args:
        database: The database session.
        account: The person.

    Returns:
        Up to 50 comments, newest first.
    """
    return commentRepository.listAccountComments(database, account.id, 50)


def fetchAllComments(database: Session, page: int = 1, pageSize: int = 30) -> PageOf[Comment]:
    """Read one page of all comments for moderation.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        pageSize: Comments per page.

    Returns:
        The page of comments, newest first.
    """
    comments, total = commentRepository.listAllComments(database, (page - 1) * pageSize, pageSize)
    return PageOf(comments, total, page, pageSize)


def addComment(database: Session, account: Account, slug: str, values: CommentInput) -> Comment:
    """Add a comment to a published post.

    Args:
        database: The database session.
        account: The signed-in blog user.
        slug: The post's web address part.
        values: The comment text.

    Returns:
        The stored comment.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    post = fetchPublishedPost(database, slug)
    comment = Comment(post_id=post.id, account_id=account.id, body=values.body)
    database.add(comment)
    database.commit()
    database.refresh(comment)
    return comment


def deleteOwnComment(database: Session, account: Account, commentId: int) -> Comment:
    """Delete a comment that the person wrote.

    Args:
        database: The database session.
        account: The signed-in blog user.
        commentId: The comment ID.

    Returns:
        The deleted comment, no longer in the database.

    Raises:
        NotFoundError: If there is no such comment.
        NotAllowedError: If someone else wrote it.
    """
    comment = findExistingComment(database, commentId)
    if comment.account_id != account.id:
        raise NotAllowedError("You can only delete your own comments.")
    database.delete(comment)
    database.commit()
    return comment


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
    comment = findExistingComment(database, commentId)
    comment.is_hidden = isHidden
    database.commit()
    return comment


def findExistingComment(database: Session, commentId: int) -> Comment:
    """Find a comment that must exist.

    Args:
        database: The database session.
        commentId: The comment ID.

    Returns:
        The comment.

    Raises:
        NotFoundError: If there is no such comment.
    """
    comment = commentRepository.findComment(database, commentId)
    if comment is None:
        raise NotFoundError("This comment doesn't exist.")
    return comment
