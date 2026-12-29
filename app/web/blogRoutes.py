"""HTML pages for readers and signed-in blog users."""

from typing import Annotated

from fastapi import APIRouter, Form, Query, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from ..api.blogRoutes import DatabaseId
from ..auth.dependencies import DatabaseSession, PageUser, PageVisitor, SignedInPerson, UserForm
from ..auth.routes import chooseReturnPath
from ..services import commentService, postService
from ..services.schemas import COMMENT_MAX_LENGTH, CommentInput
from .rendering import renderPage

router = APIRouter(include_in_schema=False)


@router.get("/")
def showHome(
    request: Request,
    database: DatabaseSession,
    person: PageVisitor,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    tag: Annotated[str, Query(max_length=180)] = "",
    search: Annotated[str, Query(max_length=100)] = "",
) -> HTMLResponse:
    """Show the published posts.

    Args:
        request: The page request.
        database: The database session.
        person: The signed-in blog user, if any.
        page: The page number.
        tag: Only posts with this tag slug.
        search: Words to look for.

    Returns:
        The home page.
    """
    return renderPage(
        request,
        "home.html",
        person=person,
        posts=postService.fetchPublishedPosts(database, page, 10, tag, search),
        tags=postService.fetchPublishedTags(database),
        activeTag=tag,
        search=search,
    )


def showPostPage(
    request: Request, database: Session, person: SignedInPerson | None, slug: str, draft: str = "", problem: str = ""
) -> HTMLResponse:
    """Render a post with its comments.

    Args:
        request: The page request.
        database: The database session.
        person: The signed-in blog user, if any.
        slug: The post's web address part.
        draft: Comment text to put back in the form.
        problem: What was wrong with the comment, if anything.

    Returns:
        The post page.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return renderPage(
        request,
        "post.html",
        422 if problem else 200,
        person=person,
        post=postService.fetchPublishedPost(database, slug),
        comments=commentService.fetchVisibleComments(database, slug),
        commentLimit=COMMENT_MAX_LENGTH,
        draft=draft,
        problem=problem,
    )


@router.get("/posts/{slug}")
def showPost(request: Request, database: DatabaseSession, person: PageVisitor, slug: str) -> HTMLResponse:
    """Show one published post.

    Args:
        request: The page request.
        database: The database session.
        person: The signed-in blog user, if any.
        slug: The post's web address part.

    Returns:
        The post page.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    return showPostPage(request, database, person, slug)


@router.post("/posts/{slug}/comments", response_model=None)
def submitComment(
    request: Request, database: DatabaseSession, person: UserForm, slug: str, body: Annotated[str, Form()] = ""
) -> HTMLResponse | RedirectResponse:
    """Add a comment from the form under a post.

    Args:
        request: The form request.
        database: The database session.
        person: The signed-in blog user.
        slug: The post's web address part.
        body: The comment text.

    Returns:
        A redirect to the new comment, or the page with an error message.

    Raises:
        NotFoundError: If the post doesn't exist or is a draft.
    """
    try:
        values = CommentInput(body=body)
    except ValidationError:
        problem = f"Write between 1 and {COMMENT_MAX_LENGTH:,} characters."
        return showPostPage(request, database, person, slug, body, problem)
    comment = commentService.addComment(database, person.account, slug, values)
    return RedirectResponse(f"/posts/{slug}#comment-{comment.id}", status.HTTP_303_SEE_OTHER)


@router.post("/comments/{commentId}/delete")
def submitCommentDeletion(
    database: DatabaseSession, person: UserForm, commentId: DatabaseId, returnPath: Annotated[str, Form()] = "/profile"
) -> RedirectResponse:
    """Delete one of the person's own comments.

    Args:
        database: The database session.
        person: The signed-in blog user.
        commentId: The comment ID.
        returnPath: The page the form was on.

    Returns:
        A redirect to that page.

    Raises:
        NotAllowedError: If someone else wrote the comment.
        NotFoundError: If there is no such comment.
    """
    commentService.deleteOwnComment(database, person.account, commentId)
    return RedirectResponse(chooseReturnPath(returnPath, "/profile"), status.HTTP_303_SEE_OTHER)


@router.get("/profile")
def showProfile(request: Request, database: DatabaseSession, person: PageUser) -> HTMLResponse:
    """Show the person's account and their own comments.

    Args:
        request: The page request.
        database: The database session.
        person: The signed-in blog user.

    Returns:
        The profile page.
    """
    comments = commentService.fetchAccountComments(database, person.account)
    return renderPage(request, "profile.html", person=person, comments=comments)


@router.get("/about")
def showAbout(request: Request, person: PageVisitor) -> HTMLResponse:
    """Show what the blog is about.

    Args:
        request: The page request.
        person: The signed-in blog user, if any.

    Returns:
        The about page.
    """
    return renderPage(request, "about.html", person=person)
