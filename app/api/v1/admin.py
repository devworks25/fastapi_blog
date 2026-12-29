"""JSON endpoints for administrators. Every route requires an admin token."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.dependencies import DatabaseSession, SignedInAdmin, requireAdmin
from app.models import Account, Comment, Post, PostStatus
from app.schemas.account import ProfileResponse
from app.schemas.comment import AdminCommentResponse, CommentListResponse
from app.schemas.common import (
    DatabaseId,
    ErrorResponse,
    PageNumber,
    PageSize,
    SearchText,
)
from app.schemas.post import (
    ImageResponse,
    NewPostInput,
    PostInput,
    PostListResponse,
    PostResponse,
)
from app.services import comment_service, image_service, post_service

router = APIRouter(
    prefix="/admin",
    tags=["Administration"],
    dependencies=[Depends(requireAdmin)],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)


@router.get("/me", response_model=ProfileResponse)
def readAdminProfile(account: SignedInAdmin) -> Account:
    """Read the administrator's own profile.

    Args:
        account: The caller.

    Returns:
        The administrator's account.
    """
    return account


@router.get("/posts", response_model=PostListResponse)
def readAllPosts(
    database: DatabaseSession,
    page: PageNumber = 1,
    page_size: PageSize = 20,
    status: PostStatus | None = None,
    search: SearchText = "",
) -> dict[str, Any]:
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
    posts, total = post_service.fetchAllPosts(database, page, page_size, status, search)
    return {"data": posts, "total": total, "page": page, "page_size": page_size}


@router.post(
    "/posts",
    response_model=PostResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
def writePost(database: DatabaseSession, account: SignedInAdmin, newPost: NewPostInput) -> Post:
    """Create a draft, or publish at once.

    Args:
        database: The database session.
        account: The administrator.
        newPost: The post's content.

    Returns:
        The new post.

    Raises:
        ConflictError: If the slug is taken.
        InvalidInputError: If the slug or a tag has no letters or digits.
    """
    return post_service.createPost(database, account, newPost, newPost.publish)


@router.get("/posts/{postId}", response_model=PostResponse, responses={404: {"model": ErrorResponse}})
def readAnyPost(database: DatabaseSession, postId: DatabaseId) -> Post:
    """Read a post, published or not.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The complete post.

    Raises:
        NotFoundError: If there is no such post.
    """
    return post_service.fetchPost(database, postId)


@router.put(
    "/posts/{postId}",
    response_model=PostResponse,
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def replacePost(database: DatabaseSession, postId: DatabaseId, postInput: PostInput) -> Post:
    """Replace a post's content without changing whether it is published.

    Args:
        database: The database session.
        postId: The post ID.
        postInput: The new content.

    Returns:
        The changed post.

    Raises:
        NotFoundError: If there is no such post.
        ConflictError: If the slug is taken.
        InvalidInputError: If the slug or a tag has no letters or digits.
    """
    return post_service.updatePost(database, postId, postInput)


@router.post(
    "/posts/{postId}/publish", response_model=PostResponse, responses={404: {"model": ErrorResponse}}
)
def makePostPublic(database: DatabaseSession, postId: DatabaseId) -> Post:
    """Publish a post.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The published post.

    Raises:
        NotFoundError: If there is no such post.
    """
    return post_service.publishPost(database, postId)


@router.post(
    "/posts/{postId}/unpublish", response_model=PostResponse, responses={404: {"model": ErrorResponse}}
)
def makePostDraft(database: DatabaseSession, postId: DatabaseId) -> Post:
    """Turn a published post back into a draft.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The draft.

    Raises:
        NotFoundError: If there is no such post.
    """
    return post_service.unpublishPost(database, postId)


@router.delete(
    "/posts/{postId}", status_code=status.HTTP_204_NO_CONTENT, responses={404: {"model": ErrorResponse}}
)
def removePost(database: DatabaseSession, postId: DatabaseId) -> None:
    """Delete a post and its comments permanently.

    Args:
        database: The database session.
        postId: The post ID.

    Raises:
        NotFoundError: If there is no such post.
    """
    post_service.deletePost(database, postId)


@router.post("/images", response_model=ImageResponse, status_code=status.HTTP_201_CREATED)
def uploadImage(file: Annotated[UploadFile, File()]) -> dict[str, str]:
    """Store a cover image.

    Args:
        file: A JPEG, PNG or WebP image of up to 8 MB.

    Returns:
        The path to use as cover_image.

    Raises:
        InvalidInputError: If the file isn't an acceptable image.
        ServiceUnavailableError: If the image folder can't be written.
    """
    # One byte more than allowed is enough to notice that a file is too large.
    imageBytes = file.file.read(image_service.MAX_UPLOAD_BYTES + 1)
    return {"path": image_service.saveCoverImage(imageBytes)}


@router.get("/comments", response_model=CommentListResponse)
def readAllComments(
    database: DatabaseSession,
    page: PageNumber = 1,
    page_size: PageSize = 30,
) -> dict[str, Any]:
    """List all comments, hidden ones included.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        page_size: Comments per page.

    Returns:
        One page of comments, newest first.
    """
    comments, total = comment_service.fetchAllComments(database, page, page_size)
    return {"data": comments, "total": total, "page": page, "page_size": page_size}


@router.post(
    "/comments/{commentId}/hide",
    response_model=AdminCommentResponse,
    responses={404: {"model": ErrorResponse}},
)
def hideComment(database: DatabaseSession, commentId: DatabaseId) -> Comment:
    """Hide a comment from readers.

    Args:
        database: The database session.
        commentId: The comment ID.

    Returns:
        The hidden comment.

    Raises:
        NotFoundError: If there is no such comment.
    """
    return comment_service.setCommentHidden(database, commentId, True)


@router.post(
    "/comments/{commentId}/show",
    response_model=AdminCommentResponse,
    responses={404: {"model": ErrorResponse}},
)
def showComment(database: DatabaseSession, commentId: DatabaseId) -> Comment:
    """Show a hidden comment again.

    Args:
        database: The database session.
        commentId: The comment ID.

    Returns:
        The visible comment.

    Raises:
        NotFoundError: If there is no such comment.
    """
    return comment_service.setCommentHidden(database, commentId, False)
