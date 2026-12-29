"""HTML pages for administrators. Every route requires an admin session."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from ..api.blogRoutes import DatabaseId
from ..auth.dependencies import AdminForm, DatabaseSession, PageAdmin, SignedInPerson, requirePageAdmin
from ..core.errors import BlogError, ConflictError, InvalidInputError
from ..db.models import Post, PostStatus
from ..services import commentService, imageService, postService
from ..services.schemas import PostInput
from .rendering import renderPage, renderPostContent

router = APIRouter(prefix="/admin", include_in_schema=False, dependencies=[Depends(requirePageAdmin)])

NOTICES = {
    "saved": "Changes saved.",
    "published": "Published. Readers can see this post now.",
    "unpublished": "Unpublished. The post is a draft again.",
    "deleted": "Post deleted.",
}
FIELD_NAMES = {
    "title": "Title",
    "content": "Content",
    "summary": "Summary",
    "slug": "Web address",
    "author_name": "Author",
    "cover_image": "Cover image",
    "tags": "Tags",
}


def readPostForm(
    title: Annotated[str, Form()] = "",
    content: Annotated[str, Form()] = "",
    summary: Annotated[str, Form()] = "",
    slug: Annotated[str, Form()] = "",
    author_name: Annotated[str, Form()] = "",
    cover_image: Annotated[str, Form()] = "",
    tags: Annotated[str, Form()] = "",
) -> dict[str, str]:
    """Collect the editor's fields exactly as entered.

    Args:
        title: The title.
        content: The Markdown content.
        summary: The summary.
        slug: The web address part.
        author_name: The author's name.
        cover_image: The image path or address.
        tags: Tag names separated by commas.

    Returns:
        The entered values by field name.
    """
    return {
        "title": title,
        "content": content.replace("\r\n", "\n"),
        "summary": summary,
        "slug": slug,
        "author_name": author_name,
        "cover_image": cover_image,
        "tags": tags,
    }


PostForm = Annotated[dict[str, str], Depends(readPostForm)]


def describePost(post: Post) -> dict[str, str]:
    """Turn a stored post into editor field values.

    Args:
        post: The post.

    Returns:
        The values by field name.
    """
    values = {name: getattr(post, name) or "" for name in FIELD_NAMES if name != "tags"}
    return {**values, "tags": ", ".join(tag.name for tag in post.tags)}


def describeProblem(error: ValidationError | BlogError) -> str:
    """Explain what has to change before a post can be saved.

    Args:
        error: The validation or rule error.

    Returns:
        One readable sentence per problem.
    """
    if isinstance(error, BlogError):
        return str(error)
    problems = []
    for entry in error.errors():
        name = FIELD_NAMES.get(str(entry["loc"][0]), "A field") if entry["loc"] else "A field"
        message = "is required" if entry["type"] == "string_too_short" else entry["msg"].removeprefix("Value error, ")
        problems.append(f"{name}: {message}.")
    return " ".join(problems)


def showEditor(
    request: Request,
    person: SignedInPerson,
    values: dict[str, Any],
    post: Post | None,
    problem: str = "",
    notice: str = "",
    statusCode: int = 200,
) -> HTMLResponse:
    """Render the post editor.

    Args:
        request: The page request.
        person: The signed-in administrator.
        values: The field values to show.
        post: The stored post, or None for a new one.
        problem: What has to be fixed, if anything.
        notice: The key of a success message, if any.
        statusCode: The HTTP status.

    Returns:
        The editor page.
    """
    return renderPage(
        request,
        "admin/editor.html",
        statusCode,
        person=person,
        values=values,
        post=post,
        problem=problem,
        notice=NOTICES.get(notice, ""),
    )


def storePostForm(
    database: Session, person: SignedInPerson, form: dict[str, str], cover: UploadFile | None, postId: int | None,
    publish: bool,
) -> Post:
    """Validate the editor's values and save them.

    Args:
        database: The database session.
        person: The signed-in administrator.
        form: The entered values. An uploaded cover image replaces cover_image.
        cover: The uploaded image, if any.
        postId: The post to change, or None to create one.
        publish: Whether to publish as well.

    Returns:
        The stored post.

    Raises:
        pydantic.ValidationError: If a field is missing or too long.
        InvalidInputError: If the image, slug or a tag isn't acceptable.
        ConflictError: If the slug is taken.
        NotFoundError: If the post doesn't exist.
    """
    names = [name for name in form["tags"].split(",") if name.strip()]
    values = PostInput(**{**form, "tags": names})
    if cover is not None and cover.filename:
        path = imageService.saveCoverImage(cover.file.read(imageService.MAX_UPLOAD_BYTES + 1))
        form["cover_image"] = path
        values = values.model_copy(update={"cover_image": path})
    if postId is None:
        return postService.createPost(database, person.account, values, publish)
    return postService.updatePost(database, postId, values, publish)


@router.get("")
def showDashboard(
    request: Request,
    database: DatabaseSession,
    person: PageAdmin,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    status: PostStatus | None = None,
    search: Annotated[str, Query(max_length=100)] = "",
    notice: str = "",
) -> HTMLResponse:
    """List all posts for administrators.

    Args:
        request: The page request.
        database: The database session.
        person: The signed-in administrator.
        page: The page number.
        status: Only drafts or only published posts.
        search: Words to look for.
        notice: The key of a success message, if any.

    Returns:
        The dashboard.
    """
    return renderPage(
        request,
        "admin/dashboard.html",
        person=person,
        posts=postService.fetchAllPosts(database, page, 20, status, search),
        activeStatus=status.value if status else "",
        search=search,
        notice=NOTICES.get(notice, ""),
    )


@router.get("/posts/new")
def showNewPost(request: Request, person: PageAdmin) -> HTMLResponse:
    """Show an empty editor.

    Args:
        request: The page request.
        person: The signed-in administrator.

    Returns:
        The editor page.
    """
    values = {**dict.fromkeys(FIELD_NAMES, ""), "author_name": person.account.display_name}
    return showEditor(request, person, values, None)


@router.post("/posts", response_model=None)
def submitNewPost(
    request: Request,
    database: DatabaseSession,
    person: AdminForm,
    form: PostForm,
    coverFile: Annotated[UploadFile | None, File()] = None,
    action: Annotated[str, Form()] = "save",
) -> HTMLResponse | RedirectResponse:
    """Create a post from the editor.

    Args:
        request: The form request.
        database: The database session.
        person: The signed-in administrator.
        form: The entered values.
        coverFile: An uploaded cover image, if any.
        action: "publish" to publish at once, anything else to save a draft.

    Returns:
        A redirect to the stored post, or the editor with an error message.
    """
    publish = action == "publish"
    try:
        post = storePostForm(database, person, form, coverFile, None, publish)
    except (ValidationError, InvalidInputError, ConflictError) as error:
        return showEditor(request, person, form, None, describeProblem(error), statusCode=422)
    notice = "published" if publish else "saved"
    return RedirectResponse(f"/admin/posts/{post.id}/edit?notice={notice}", status.HTTP_303_SEE_OTHER)


@router.get("/posts/{postId}/edit")
def showPostEditor(
    request: Request, database: DatabaseSession, person: PageAdmin, postId: DatabaseId, notice: str = ""
) -> HTMLResponse:
    """Show the editor for an existing post.

    Args:
        request: The page request.
        database: The database session.
        person: The signed-in administrator.
        postId: The post ID.
        notice: The key of a success message, if any.

    Returns:
        The editor page.

    Raises:
        NotFoundError: If there is no such post.
    """
    post = postService.fetchPost(database, postId)
    return showEditor(request, person, describePost(post), post, notice=notice)


@router.post("/posts/{postId}", response_model=None)
def submitPostChanges(
    request: Request,
    database: DatabaseSession,
    person: AdminForm,
    postId: DatabaseId,
    form: PostForm,
    coverFile: Annotated[UploadFile | None, File()] = None,
    action: Annotated[str, Form()] = "save",
) -> HTMLResponse | RedirectResponse:
    """Save changes from the editor.

    Args:
        request: The form request.
        database: The database session.
        person: The signed-in administrator.
        postId: The post ID.
        form: The entered values.
        coverFile: An uploaded cover image, if any.
        action: "publish" to publish as well, anything else to only save.

    Returns:
        A redirect to the stored post, or the editor with an error message.

    Raises:
        NotFoundError: If there is no such post.
    """
    publish = action == "publish"
    try:
        storePostForm(database, person, form, coverFile, postId, publish)
    except (ValidationError, InvalidInputError, ConflictError) as error:
        database.rollback()
        post = postService.fetchPost(database, postId)
        return showEditor(request, person, form, post, describeProblem(error), statusCode=422)
    notice = "published" if publish else "saved"
    return RedirectResponse(f"/admin/posts/{postId}/edit?notice={notice}", status.HTTP_303_SEE_OTHER)


@router.post("/posts/{postId}/unpublish")
def submitUnpublish(database: DatabaseSession, person: AdminForm, postId: DatabaseId) -> RedirectResponse:
    """Turn a published post back into a draft.

    Args:
        database: The database session.
        person: The signed-in administrator.
        postId: The post ID.

    Returns:
        A redirect to the editor.

    Raises:
        NotFoundError: If there is no such post.
    """
    postService.unpublishPost(database, postId)
    return RedirectResponse(f"/admin/posts/{postId}/edit?notice=unpublished", status.HTTP_303_SEE_OTHER)


@router.post("/posts/{postId}/delete")
def submitPostDeletion(database: DatabaseSession, person: AdminForm, postId: DatabaseId) -> RedirectResponse:
    """Delete a post and its comments permanently.

    Args:
        database: The database session.
        person: The signed-in administrator.
        postId: The post ID.

    Returns:
        A redirect to the dashboard.

    Raises:
        NotFoundError: If there is no such post.
    """
    postService.deletePost(database, postId)
    return RedirectResponse("/admin?notice=deleted", status.HTTP_303_SEE_OTHER)


@router.post("/preview")
def previewContent(person: AdminForm, content: Annotated[str, Form(max_length=200_000)] = "") -> HTMLResponse:
    """Render the editor's content the way readers will see it.

    Args:
        person: The signed-in administrator.
        content: The Markdown content.

    Returns:
        A safe HTML fragment.
    """
    return HTMLResponse(renderPostContent(content))


@router.get("/comments")
def showComments(
    request: Request,
    database: DatabaseSession,
    person: PageAdmin,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
) -> HTMLResponse:
    """List all comments for moderation.

    Args:
        request: The page request.
        database: The database session.
        person: The signed-in administrator.
        page: The page number.

    Returns:
        The moderation page.
    """
    comments = commentService.fetchAllComments(database, page)
    return renderPage(request, "admin/comments.html", person=person, comments=comments)


@router.post("/comments/{commentId}/{action}")
def submitModeration(
    database: DatabaseSession,
    person: AdminForm,
    commentId: DatabaseId,
    action: str,
    page: Annotated[int, Form(ge=1)] = 1,
) -> RedirectResponse:
    """Hide a comment or show it again.

    Args:
        database: The database session.
        person: The signed-in administrator.
        commentId: The comment ID.
        action: "hide" or "show".
        page: The moderation page to return to.

    Returns:
        A redirect to the moderation page.

    Raises:
        InvalidInputError: If the action is unknown.
        NotFoundError: If there is no such comment.
    """
    if action not in ("hide", "show"):
        raise InvalidInputError("Choose to hide or show the comment.")
    commentService.setCommentHidden(database, commentId, action == "hide")
    return RedirectResponse(f"/admin/comments?page={page}#comment-{commentId}", status.HTTP_303_SEE_OTHER)
