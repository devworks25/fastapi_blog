"""Endpoints for reading published posts and their tags. No sign-in needed."""

from fastapi import APIRouter, Depends

from app.dependencies import getPostService
from app.schemas.common import ErrorResponse, PageNumber, PageSize, SearchText, TagSlug
from app.schemas.post import PostListResponse, PostResponse, TagWithCountResponse
from app.services.post_service import PostService

router = APIRouter(tags=["Posts"])


@router.get("/posts", response_model=PostListResponse)
async def readPosts(
    page: PageNumber = 1,
    page_size: PageSize = 10,
    tag: TagSlug = "",
    search: SearchText = "",
    postService: PostService = Depends(getPostService),
) -> PostListResponse:
    """List published posts, newest first.

    Args:
        page: The page number, starting at 1.
        page_size: Posts per page.
        tag: Only posts with this tag slug.
        search: Words to look for.
        postService: Does the work.

    Returns:
        One page of posts without their full content.
    """
    return await postService.listPublishedPosts(page, page_size, tag, search)


@router.get("/posts/{slug}", response_model=PostResponse, responses={404: {"model": ErrorResponse}})
async def readPost(slug: str, postService: PostService = Depends(getPostService)) -> PostResponse:
    """Read one published post.

    Args:
        slug: The post's web address part.
        postService: Does the work.

    Returns:
        The complete post.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return await postService.getPublishedPost(slug)


@router.get("/tags", response_model=list[TagWithCountResponse])
async def readTags(postService: PostService = Depends(getPostService)) -> list[TagWithCountResponse]:
    """List the tags of published posts.

    Args:
        postService: Does the work.

    Returns:
        The tags, most used first.
    """
    return await postService.listPublishedTags()
