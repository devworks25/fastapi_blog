"""JSON endpoints for readers and signed-in blog users."""

from typing import Any

from fastapi import APIRouter, status

from app.auth.access import DatabaseSession, SignedInUser
from app.model.models import Account, Comment, Post
from app.model.schemas import (
    CommentInput,
    CommentResponse,
    DatabaseId,
    ErrorResponse,
    PageNumber,
    PageSize,
    PostListResponse,
    PostResponse,
    ProfileResponse,
    SearchText,
    TagSlug,
    TagWithCountResponse,
)
from app.services import commentService, postService

router = APIRouter(prefix="/api/v1", tags=["Blog"])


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
    posts, total = postService.fetchPublishedPosts(database, page, page_size, tag, search)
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
    return postService.fetchPublishedPost(database, slug)


@router.get("/tags", response_model=list[TagWithCountResponse])
def readTags(database: DatabaseSession) -> list[dict[str, Any]]:
    """List the tags of published posts.

    Args:
        database: The database session.

    Returns:
        The tags, most used first.
    """
    tags = []
    for tag, postCount in postService.fetchPublishedTags(database):
        tags.append({"name": tag.name, "slug": tag.slug, "post_count": postCount})
    return tags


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
    return commentService.fetchVisibleComments(database, slug)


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
    return commentService.addComment(database, account, slug, commentInput)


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
    commentService.deleteOwnComment(database, account, commentId)


@router.get("/me", response_model=ProfileResponse, responses={401: {"model": ErrorResponse}})
def readProfile(account: SignedInUser) -> Account:
    """Read the caller's own profile.

    Args:
        account: The caller.

    Returns:
        The blog user's account.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
    """
    return account
