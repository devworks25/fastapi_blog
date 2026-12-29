"""JSON endpoints for readers and signed-in blog users."""

from typing import Annotated

from fastapi import APIRouter, Path, Query, status

from ..auth.dependencies import ApiUser, DatabaseSession
from ..services import commentService, postService
from ..services.schemas import CommentInput
from .schemas import CommentData, ErrorData, PostData, PostPage, PostSummary, ProfileData, TagCount

DatabaseId = Annotated[int, Path(ge=1, le=2**31 - 1)]
router = APIRouter(prefix="/api/v1", tags=["Blog"])


@router.get("/posts")
def readPosts(
    database: DatabaseSession,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 10,
    tag: Annotated[str, Query(max_length=180)] = "",
    search: Annotated[str, Query(max_length=100)] = "",
) -> PostPage:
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
    result = postService.fetchPublishedPosts(database, page, page_size, tag, search)
    posts = [PostSummary.model_validate(post) for post in result.items]
    return PostPage(data=posts, total=result.total, page=page, page_size=page_size)


@router.get("/posts/{slug}", responses={404: {"model": ErrorData}})
def readPost(database: DatabaseSession, slug: str) -> PostData:
    """Read one published post.

    Args:
        database: The database session.
        slug: The post's web address part.

    Returns:
        The complete post.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return PostData.model_validate(postService.fetchPublishedPost(database, slug))


@router.get("/tags")
def readTags(database: DatabaseSession) -> list[TagCount]:
    """List the tags of published posts.

    Args:
        database: The database session.

    Returns:
        The tags, most used first.
    """
    return [
        TagCount(name=tag.name, slug=tag.slug, post_count=count)
        for tag, count in postService.fetchPublishedTags(database)
    ]


@router.get("/posts/{slug}/comments", responses={404: {"model": ErrorData}})
def readComments(database: DatabaseSession, slug: str) -> list[CommentData]:
    """List the visible comments on a published post.

    Args:
        database: The database session.
        slug: The post's web address part.

    Returns:
        The comments, oldest first.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return [CommentData.model_validate(comment) for comment in commentService.fetchVisibleComments(database, slug)]


@router.post(
    "/posts/{slug}/comments",
    status_code=status.HTTP_201_CREATED,
    responses={401: {"model": ErrorData}, 404: {"model": ErrorData}},
)
def writeComment(database: DatabaseSession, account: ApiUser, slug: str, values: CommentInput) -> CommentData:
    """Add a comment as the signed-in blog user.

    Args:
        database: The database session.
        account: The caller.
        slug: The post's web address part.
        values: The comment text.

    Returns:
        The new comment.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return CommentData.model_validate(commentService.addComment(database, account, slug, values))


@router.delete(
    "/comments/{commentId}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={401: {"model": ErrorData}, 403: {"model": ErrorData}, 404: {"model": ErrorData}},
)
def removeComment(database: DatabaseSession, account: ApiUser, commentId: DatabaseId) -> None:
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


@router.get("/me", responses={401: {"model": ErrorData}})
def readProfile(account: ApiUser) -> ProfileData:
    """Read the caller's own profile.

    Args:
        account: The caller.

    Returns:
        The blog user's account.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
    """
    return ProfileData.model_validate(account)
