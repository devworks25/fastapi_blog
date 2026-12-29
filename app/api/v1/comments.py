"""Endpoints for reading, writing and deleting comments."""

from fastapi import APIRouter, status

from app.dependencies import DatabaseSession, SignedInUser
from app.models import Comment
from app.schemas.comment import CommentInput, CommentResponse
from app.schemas.common import DatabaseId, ErrorResponse
from app.services import comment_service

router = APIRouter(tags=["Comments"])


@router.get(
    "/posts/{slug}/comments", response_model=list[CommentResponse], responses={404: {"model": ErrorResponse}}
)
def readComments(database: DatabaseSession, slug: str) -> list[Comment]:
    """List the visible comments on a published post.

    Args:
        database: The database session.
        slug: The post's web address part.

    Returns:
        The comments, oldest first.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return comment_service.fetchVisibleComments(database, slug)


@router.post(
    "/posts/{slug}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def writeComment(
    database: DatabaseSession, account: SignedInUser, slug: str, commentInput: CommentInput
) -> Comment:
    """Add a comment as the signed-in blog user.

    Args:
        database: The database session.
        account: The caller.
        slug: The post's web address part.
        commentInput: The comment text.

    Returns:
        The new comment.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return comment_service.addComment(database, account, slug, commentInput)


@router.delete(
    "/comments/{commentId}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
def removeComment(database: DatabaseSession, account: SignedInUser, commentId: DatabaseId) -> None:
    """Delete one of the caller's own comments.

    Args:
        database: The database session.
        account: The caller.
        commentId: The comment ID.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
        NotAllowedError: If someone else wrote the comment.
        NotFoundError: If there is no such comment.
    """
    comment_service.deleteOwnComment(database, account, commentId)
