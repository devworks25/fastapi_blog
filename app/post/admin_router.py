"""Endpoints for administrators who manage posts.

main.py adds /api/v1/admin to the addresses and the check for administrators.
"""

from fastapi import APIRouter, Depends, status

from app.account.models import Account
from app.auth.dependencies import requireAdmin
from app.core.schemas import DatabaseId, ErrorResponse, PageNumber, PageSize, SearchText
from app.post.models import PostStatus
from app.post.schemas import NewPostInput, PostInput, PostListResponse, PostResponse
from app.post.service import PostService, getPostService

router = APIRouter()


@router.get("/posts", response_model=PostListResponse)
async def readAllPosts(
    page: PageNumber = 1,
    page_size: PageSize = 20,
    status: PostStatus | None = None,
    search: SearchText = "",
    postService: PostService = Depends(getPostService),
) -> PostListResponse:
    """List posts, drafts included.

    Args:
        page: The page number, starting at 1.
        page_size: Posts per page.
        status: Only drafts or only published posts.
        search: Words to look for.
        postService: Does the work.

    Returns:
        One page of posts.
    """
    return await postService.listAllPosts(page, page_size, status, search)


@router.post(
    "/posts",
    response_model=PostResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
async def writePost(
    newPost: NewPostInput,
    account: Account = Depends(requireAdmin),
    postService: PostService = Depends(getPostService),
) -> PostResponse:
    """Create a draft, or publish at once.

    Args:
        newPost: The post's content.
        account: The administrator.
        postService: Does the work.

    Returns:
        The new post.

    Raises:
        ConflictError: If the slug is taken.
        InvalidInputError: If the slug or a tag has no letters or digits.
    """
    return await postService.createPost(account, newPost)


@router.get("/posts/{postId}", response_model=PostResponse, responses={404: {"model": ErrorResponse}})
async def readAnyPost(postId: DatabaseId, postService: PostService = Depends(getPostService)) -> PostResponse:
    """Read a post, published or not.

    Args:
        postId: The post ID.
        postService: Does the work.

    Returns:
        The complete post.

    Raises:
        NotFoundError: If there is no such post.
    """
    return await postService.getPost(postId)


@router.put(
    "/posts/{postId}",
    response_model=PostResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
async def replacePost(
    postId: DatabaseId, postInput: PostInput, postService: PostService = Depends(getPostService)
) -> PostResponse:
    """Replace a post's content without changing whether it is published.

    Args:
        postId: The post ID.
        postInput: The new content.
        postService: Does the work.

    Returns:
        The changed post.

    Raises:
        NotFoundError: If there is no such post.
        ConflictError: If the slug is taken.
        InvalidInputError: If the slug or a tag has no letters or digits.
    """
    return await postService.updatePost(postId, postInput)


@router.post(
    "/posts/{postId}/publish", response_model=PostResponse, responses={404: {"model": ErrorResponse}}
)
async def makePostPublic(
    postId: DatabaseId, postService: PostService = Depends(getPostService)
) -> PostResponse:
    """Publish a post.

    Args:
        postId: The post ID.
        postService: Does the work.

    Returns:
        The published post.

    Raises:
        NotFoundError: If there is no such post.
    """
    return await postService.publishPost(postId)


@router.post(
    "/posts/{postId}/unpublish", response_model=PostResponse, responses={404: {"model": ErrorResponse}}
)
async def makePostDraft(
    postId: DatabaseId, postService: PostService = Depends(getPostService)
) -> PostResponse:
    """Turn a published post back into a draft.

    Args:
        postId: The post ID.
        postService: Does the work.

    Returns:
        The draft.

    Raises:
        NotFoundError: If there is no such post.
    """
    return await postService.unpublishPost(postId)


@router.delete(
    "/posts/{postId}", status_code=status.HTTP_204_NO_CONTENT, responses={404: {"model": ErrorResponse}}
)
async def removePost(postId: DatabaseId, postService: PostService = Depends(getPostService)) -> None:
    """Delete a post and its comments permanently.

    Args:
        postId: The post ID.
        postService: Does the work.

    Raises:
        NotFoundError: If there is no such post.
    """
    await postService.deletePost(postId)
