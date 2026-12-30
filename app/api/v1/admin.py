"""JSON endpoints for administrators. Every route requires an admin token."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile, status

from app.dependencies import (
    getCommentService,
    getImageService,
    getPostService,
    requireAdmin,
)
from app.models import Account, PostStatus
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
from app.services.comment_service import CommentService
from app.services.image_service import MAX_UPLOAD_BYTES, ImageService
from app.services.post_service import PostService

router = APIRouter(
    prefix="/admin",
    tags=["Administration"],
    dependencies=[Depends(requireAdmin)],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
)


@router.get("/me", response_model=ProfileResponse)
async def readAdminProfile(account: Account = Depends(requireAdmin)) -> Account:
    """Read the administrator's own profile.

    Args:
        account: The caller.

    Returns:
        The administrator's account.
    """
    return account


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


@router.post("/images", response_model=ImageResponse, status_code=status.HTTP_201_CREATED)
async def uploadImage(
    file: Annotated[UploadFile, File()], imageService: ImageService = Depends(getImageService)
) -> ImageResponse:
    """Store a cover image.

    Args:
        file: A JPEG, PNG, WebP or AVIF image of up to 8 MB.
        imageService: Does the work.

    Returns:
        The path to use as cover_image.

    Raises:
        InvalidInputError: If the file isn't an acceptable image.
        ServiceUnavailableError: If the image folder can't be written.
    """
    # One byte more than allowed is enough to notice that a file is too large.
    imageBytes = await file.read(MAX_UPLOAD_BYTES + 1)
    return await imageService.saveCoverImage(imageBytes)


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
