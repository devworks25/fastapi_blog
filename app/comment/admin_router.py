"""Endpoints for administrators who manage comments.

main.py adds /api/v1/admin to the addresses and the check for administrators.
"""

from fastapi import APIRouter, Depends, status

from app.comment.schemas import AdminCommentResponse, CommentListResponse
from app.comment.service import CommentService, getCommentService
from app.core.schemas import DatabaseId, ErrorResponse, PageNumber, PageSize

router = APIRouter()


@router.get("/comments", response_model=CommentListResponse)
async def readAllComments(
    page: PageNumber = 1,
    page_size: PageSize = 30,
    is_hidden: bool | None = None,
    commentService: CommentService = Depends(getCommentService),
) -> CommentListResponse:
    """List all comments, hidden ones included.

    Args:
        page: The page number, starting at 1.
        page_size: Comments per page.
        is_hidden: Only hidden or only visible comments. Hidden ones wait for approval.
        commentService: Does the work.

    Returns:
        One page of comments, newest first.
    """
    return await commentService.listAllComments(page, page_size, is_hidden)


@router.post(
    "/comments/{commentId}/hide",
    response_model=AdminCommentResponse,
    responses={404: {"model": ErrorResponse}},
)
async def hideComment(
    commentId: DatabaseId, commentService: CommentService = Depends(getCommentService)
) -> AdminCommentResponse:
    """Hide a comment from readers.

    Args:
        commentId: The comment ID.
        commentService: Does the work.

    Returns:
        The hidden comment.

    Raises:
        NotFoundError: If there is no such comment.
    """
    return await commentService.setCommentHidden(commentId, True)


@router.post(
    "/comments/{commentId}/show",
    response_model=AdminCommentResponse,
    responses={404: {"model": ErrorResponse}},
)
async def showComment(
    commentId: DatabaseId, commentService: CommentService = Depends(getCommentService)
) -> AdminCommentResponse:
    """Show a hidden comment again.

    Args:
        commentId: The comment ID.
        commentService: Does the work.

    Returns:
        The visible comment.

    Raises:
        NotFoundError: If there is no such comment.
    """
    return await commentService.setCommentHidden(commentId, False)


@router.delete(
    "/comments/{commentId}", status_code=status.HTTP_204_NO_CONTENT, responses={404: {"model": ErrorResponse}}
)
async def removeAnyComment(
    commentId: DatabaseId, commentService: CommentService = Depends(getCommentService)
) -> None:
    """Delete a comment permanently, whoever wrote it.

    Args:
        commentId: The comment ID.
        commentService: Does the work.

    Raises:
        NotFoundError: If there is no such comment.
    """
    await commentService.deleteAnyComment(commentId)
