"""Endpoints for reading, writing and deleting comments."""

from fastapi import APIRouter, Depends, status

from app.account.models import Account
from app.auth.dependencies import requireAccount, requireUser
from app.core.schemas import DatabaseId, ErrorResponse
from app.dependencies import getCommentService
from app.schemas.comment import CommentInput, CommentResponse
from app.services.comment_service import CommentService

router = APIRouter(tags=["Comments"])


@router.get(
    "/posts/{slug}/comments", response_model=list[CommentResponse], responses={404: {"model": ErrorResponse}}
)
async def readComments(
    slug: str, commentService: CommentService = Depends(getCommentService)
) -> list[CommentResponse]:
    """List the visible comments on a published post.

    Args:
        slug: The post's web address part.
        commentService: Does the work.

    Returns:
        The comments, oldest first.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return await commentService.listVisibleComments(slug)


@router.post(
    "/posts/{slug}/comments",
    response_model=CommentResponse,
    status_code=status.HTTP_201_CREATED,
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def writeComment(
    slug: str,
    commentInput: CommentInput,
    account: Account = Depends(requireAccount),
    commentService: CommentService = Depends(getCommentService),
) -> CommentResponse:
    """Add a comment. One by a blog user waits for approval, one by an administrator is public.

    Args:
        slug: The post's web address part.
        commentInput: The comment text.
        account: The caller.
        commentService: Does the work.

    Returns:
        The new comment.

    Raises:
        NotAuthenticatedError: If the caller has no valid token.
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return await commentService.createComment(account, slug, commentInput)


@router.delete(
    "/comments/{commentId}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)
async def removeComment(
    commentId: DatabaseId,
    account: Account = Depends(requireUser),
    commentService: CommentService = Depends(getCommentService),
) -> None:
    """Delete one of the caller's own comments.

    Args:
        commentId: The comment ID.
        account: The caller.
        commentService: Does the work.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
        NotAllowedError: If someone else wrote the comment.
        NotFoundError: If there is no such comment.
    """
    await commentService.deleteOwnComment(account, commentId)
