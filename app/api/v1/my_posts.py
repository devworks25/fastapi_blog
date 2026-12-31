"""Endpoints for blog users who write their own posts. Every route requires a blog user token."""

from fastapi import APIRouter, Depends, status

from app.account.models import Account
from app.auth.dependencies import requireUser
from app.core.schemas import DatabaseId, ErrorResponse, PageNumber, PageSize
from app.dependencies import getPostService
from app.schemas.post import PostInput, PostListResponse, PostResponse
from app.services.post_service import PostService

router = APIRouter(prefix="/me/posts", tags=["My posts"], responses={401: {"model": ErrorResponse}})


@router.get("", response_model=PostListResponse)
async def readOwnPosts(
    page: PageNumber = 1,
    page_size: PageSize = 10,
    account: Account = Depends(requireUser),
    postService: PostService = Depends(getPostService),
) -> PostListResponse:
    """List the caller's own posts, those that wait for approval included.

    Args:
        page: The page number, starting at 1.
        page_size: Posts per page.
        account: The caller.
        postService: Does the work.

    Returns:
        One page of posts, last edited first.
    """
    return await postService.listOwnPosts(account, page, page_size)


@router.post(
    "",
    response_model=PostResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
async def writeOwnPost(
    postInput: PostInput,
    account: Account = Depends(requireUser),
    postService: PostService = Depends(getPostService),
) -> PostResponse:
    """Write a post. It stays a draft until an administrator publishes it.

    Args:
        postInput: The post's content. An author name is ignored.
        account: The caller.
        postService: Does the work.

    Returns:
        The new post.

    Raises:
        ConflictError: If the slug is taken.
        InvalidInputError: If the slug or a tag has no letters or digits.
    """
    return await postService.createOwnPost(account, postInput)


@router.get("/{postId}", response_model=PostResponse, responses={404: {"model": ErrorResponse}})
async def readOwnPost(
    postId: DatabaseId,
    account: Account = Depends(requireUser),
    postService: PostService = Depends(getPostService),
) -> PostResponse:
    """Read one of the caller's own posts, published or not.

    Args:
        postId: The post ID.
        account: The caller.
        postService: Does the work.

    Returns:
        The complete post.

    Raises:
        NotFoundError: If there is no such post or someone else wrote it.
    """
    return await postService.getOwnPost(account, postId)


@router.put(
    "/{postId}",
    response_model=PostResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def replaceOwnPost(
    postId: DatabaseId,
    postInput: PostInput,
    account: Account = Depends(requireUser),
    postService: PostService = Depends(getPostService),
) -> PostResponse:
    """Replace the content of one of the caller's own posts. It waits for approval again.

    Args:
        postId: The post ID.
        postInput: The new content. An author name is ignored.
        account: The caller.
        postService: Does the work.

    Returns:
        The changed post.

    Raises:
        NotFoundError: If there is no such post or someone else wrote it.
        ConflictError: If the slug is taken.
        InvalidInputError: If the slug or a tag has no letters or digits.
    """
    return await postService.updateOwnPost(account, postId, postInput)


@router.delete(
    "/{postId}", status_code=status.HTTP_204_NO_CONTENT, responses={404: {"model": ErrorResponse}}
)
async def removeOwnPost(
    postId: DatabaseId,
    account: Account = Depends(requireUser),
    postService: PostService = Depends(getPostService),
) -> None:
    """Delete one of the caller's own posts and its comments permanently.

    Args:
        postId: The post ID.
        account: The caller.
        postService: Does the work.

    Raises:
        NotFoundError: If there is no such post or someone else wrote it.
    """
    await postService.deleteOwnPost(account, postId)
