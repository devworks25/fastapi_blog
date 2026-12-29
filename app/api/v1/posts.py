"""Endpoints for reading published posts and their tags. No sign-in needed."""

from typing import Any

from fastapi import APIRouter

from app.dependencies import DatabaseSession
from app.models import Post
from app.schemas.common import ErrorResponse, PageNumber, PageSize, SearchText, TagSlug
from app.schemas.post import PostListResponse, PostResponse, TagWithCountResponse
from app.services import post_service

router = APIRouter(tags=["Posts"])


@router.get("/posts", response_model=PostListResponse)
def readPosts(
    database: DatabaseSession,
    page: PageNumber = 1,
    page_size: PageSize = 10,
    tag: TagSlug = "",
    search: SearchText = "",
) -> dict[str, Any]:
    """List published posts, newest first.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        page_size: Posts per page.
        tag: Only posts with this tag slug.
        search: Words to look for.

    Returns:
        One page of posts without their full content.
    """
    posts, total = post_service.fetchPublishedPosts(database, page, page_size, tag, search)
    return {"data": posts, "total": total, "page": page, "page_size": page_size}


@router.get("/posts/{slug}", response_model=PostResponse, responses={404: {"model": ErrorResponse}})
def readPost(database: DatabaseSession, slug: str) -> Post:
    """Read one published post.

    Args:
        database: The database session.
        slug: The post's web address part.

    Returns:
        The complete post.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return post_service.fetchPublishedPost(database, slug)


@router.get("/tags", response_model=list[TagWithCountResponse])
def readTags(database: DatabaseSession) -> list[dict[str, Any]]:
    """List the tags of published posts.

    Args:
        database: The database session.

    Returns:
        The tags, most used first.
    """
    tags = []
    for tag, postCount in post_service.fetchPublishedTags(database):
        tags.append({"name": tag.name, "slug": tag.slug, "post_count": postCount})
    return tags
