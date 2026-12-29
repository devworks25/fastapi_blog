"""JSON endpoints for administrators. Every route requires an admin token."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from ..auth.dependencies import ApiAdmin, DatabaseSession, requireApiAdmin
from ..db.models import PostStatus
from ..services import commentService, imageService, postService
from ..services.schemas import PostInput
from .blogRoutes import DatabaseId
from .schemas import (
    CommentPage,
    ErrorData,
    ImageData,
    ModeratedComment,
    PostCreate,
    PostData,
    PostPage,
    PostSummary,
    ProfileData,
)

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["Administration"],
    dependencies=[Depends(requireApiAdmin)],
    responses={401: {"model": ErrorData}, 403: {"model": ErrorData}},
)


@router.get("/me")
def readAdminProfile(account: ApiAdmin) -> ProfileData:
    """Read the administrator's own profile.

    Args:
        account: The caller.

    Returns:
        The administrator's account.
    """
    return ProfileData.model_validate(account)


@router.get("/posts")
def readAllPosts(
    database: DatabaseSession,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    status: PostStatus | None = None,
    search: Annotated[str, Query(max_length=100)] = "",
) -> PostPage:
    """List posts, drafts included.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        page_size: Posts per page.
        status: Only drafts or only published posts.
        search: Words to look for.

    Returns:
        One page of posts.
    """
    result = postService.fetchAllPosts(database, page, page_size, status, search)
    posts = [PostSummary.model_validate(post) for post in result.items]
    return PostPage(data=posts, total=result.total, page=page, page_size=page_size)


@router.post("/posts", status_code=status.HTTP_201_CREATED, responses={409: {"model": ErrorData}})
def writePost(database: DatabaseSession, account: ApiAdmin, values: PostCreate) -> PostData:
    """Create a draft, or publish at once.

    Args:
        database: The database session.
        account: The administrator.
        values: The post's content.

    Returns:
        The new post.

    Raises:
        ConflictError: If the slug is taken.
        InvalidInputError: If the slug or a tag has no letters or digits.
    """
    return PostData.model_validate(postService.createPost(database, account, values, values.publish))


@router.get("/posts/{postId}", responses={404: {"model": ErrorData}})
def readAnyPost(database: DatabaseSession, postId: DatabaseId) -> PostData:
    """Read a post, published or not.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The complete post.

    Raises:
        NotFoundError: If there is no such post.
    """
    return PostData.model_validate(postService.fetchPost(database, postId))


@router.put("/posts/{postId}", responses={404: {"model": ErrorData}, 409: {"model": ErrorData}})
def replacePost(database: DatabaseSession, postId: DatabaseId, values: PostInput) -> PostData:
    """Replace a post's content without changing whether it is published.

    Args:
        database: The database session.
        postId: The post ID.
        values: The new content.

    Returns:
        The changed post.

    Raises:
        NotFoundError: If there is no such post.
        ConflictError: If the slug is taken.
        InvalidInputError: If the slug or a tag has no letters or digits.
    """
    return PostData.model_validate(postService.updatePost(database, postId, values))


@router.post("/posts/{postId}/publish", responses={404: {"model": ErrorData}})
def makePostPublic(database: DatabaseSession, postId: DatabaseId) -> PostData:
    """Publish a post.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The published post.

    Raises:
        NotFoundError: If there is no such post.
    """
    return PostData.model_validate(postService.publishPost(database, postId))


@router.post("/posts/{postId}/unpublish", responses={404: {"model": ErrorData}})
def makePostDraft(database: DatabaseSession, postId: DatabaseId) -> PostData:
    """Turn a published post back into a draft.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The draft.

    Raises:
        NotFoundError: If there is no such post.
    """
    return PostData.model_validate(postService.unpublishPost(database, postId))


@router.delete("/posts/{postId}", status_code=status.HTTP_204_NO_CONTENT, responses={404: {"model": ErrorData}})
def removePost(database: DatabaseSession, postId: DatabaseId) -> None:
    """Delete a post and its comments permanently.

    Args:
        database: The database session.
        postId: The post ID.

    Raises:
        NotFoundError: If there is no such post.
    """
    postService.deletePost(database, postId)


@router.post("/images", status_code=status.HTTP_201_CREATED)
def uploadImage(file: Annotated[UploadFile, File()]) -> ImageData:
    """Store a cover image.

    Args:
        file: A JPEG, PNG or WebP image of up to 8 MB.

    Returns:
        The path to use as cover_image.

    Raises:
        InvalidInputError: If the file isn't an acceptable image.
        ServiceUnavailableError: If the image folder can't be written.
    """
    return ImageData(path=imageService.saveCoverImage(file.file.read(imageService.MAX_UPLOAD_BYTES + 1)))


@router.get("/comments")
def readAllComments(
    database: DatabaseSession,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 30,
) -> CommentPage:
    """List all comments, hidden ones included.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        page_size: Comments per page.

    Returns:
        One page of comments, newest first.
    """
    result = commentService.fetchAllComments(database, page, page_size)
    comments = [ModeratedComment.model_validate(comment) for comment in result.items]
    return CommentPage(data=comments, total=result.total, page=page, page_size=page_size)


@router.post("/comments/{commentId}/hide", responses={404: {"model": ErrorData}})
def hideComment(database: DatabaseSession, commentId: DatabaseId) -> ModeratedComment:
    """Hide a comment from readers.

    Args:
        database: The database session.
        commentId: The comment ID.

    Returns:
        The hidden comment.

    Raises:
        NotFoundError: If there is no such comment.
    """
    return ModeratedComment.model_validate(commentService.setCommentHidden(database, commentId, True))


@router.post("/comments/{commentId}/show", responses={404: {"model": ErrorData}})
def showComment(database: DatabaseSession, commentId: DatabaseId) -> ModeratedComment:
    """Show a hidden comment again.

    Args:
        database: The database session.
        commentId: The comment ID.

    Returns:
        The visible comment.

    Raises:
        NotFoundError: If there is no such comment.
    """
    return ModeratedComment.model_validate(commentService.setCommentHidden(database, commentId, False))
