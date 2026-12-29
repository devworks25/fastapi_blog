"""Rules for reading, writing and publishing posts."""

from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..core.errors import ConflictError, InvalidInputError, NotFoundError
from ..db.models import Account, Post, PostStatus, Tag
from ..repositories import postRepository
from .schemas import PageOf, PostInput
from .textService import createSlug

SLUG_TAKEN_MESSAGE = "Another post already uses this web address. Choose a different one."


def fetchPublishedPosts(
    database: Session, page: int = 1, pageSize: int = 10, tagSlug: str = "", search: str = ""
) -> PageOf[Post]:
    """Read one page of the posts that readers can see.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        pageSize: Posts per page.
        tagSlug: Only posts with this tag, or an empty string.
        search: Words to look for, or an empty string.

    Returns:
        The page of posts, newest first.
    """
    posts, total = postRepository.listPosts(
        database, PostStatus.published, tagSlug, search.strip(), (page - 1) * pageSize, pageSize
    )
    return PageOf(posts, total, page, pageSize)


def fetchAllPosts(
    database: Session, page: int = 1, pageSize: int = 20, status: PostStatus | None = None, search: str = ""
) -> PageOf[Post]:
    """Read one page of posts for administrators, drafts included.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        pageSize: Posts per page.
        status: Only posts with this status, or None for all.
        search: Words to look for, or an empty string.

    Returns:
        The page of posts, last edited first unless limited to published posts.
    """
    posts, total = postRepository.listPosts(database, status, "", search.strip(), (page - 1) * pageSize, pageSize)
    return PageOf(posts, total, page, pageSize)


def fetchPublishedPost(database: Session, slug: str) -> Post:
    """Read one post that readers can see.

    Args:
        database: The database session.
        slug: The post's web address part.

    Returns:
        The published post.

    Raises:
        NotFoundError: If there is no such post or it is a draft.
    """
    post = postRepository.findPostBySlug(database, slug)
    if post is None or post.status != PostStatus.published:
        raise NotFoundError("This post doesn't exist or isn't published.")
    return post


def fetchPost(database: Session, postId: int) -> Post:
    """Read any post for an administrator.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The post, published or not.

    Raises:
        NotFoundError: If there is no such post.
    """
    post = postRepository.findPostById(database, postId)
    if post is None:
        raise NotFoundError("This post doesn't exist.")
    return post


def fetchPublishedTags(database: Session) -> list[tuple[Tag, int]]:
    """List the tags readers can browse.

    Args:
        database: The database session.

    Returns:
        Each tag with its number of published posts.
    """
    return postRepository.listPublishedTags(database)


def createPost(database: Session, author: Account, values: PostInput, publish: bool = False) -> Post:
    """Create a post as a draft, or publish it at once.

    Args:
        database: The database session.
        author: The administrator writing the post.
        values: The post's content.
        publish: Whether readers should see it immediately.

    Returns:
        The stored post.

    Raises:
        ConflictError: If the chosen slug is taken.
        InvalidInputError: If the chosen slug or a tag has no letters or digits.
    """
    post = Post(author_account_id=author.id, status=PostStatus.draft.value)
    database.add(post)
    with database.no_autoflush:
        applyInput(database, post, values, author.display_name)
    if publish:
        markPublished(post)
    return savePost(database, post)


def updatePost(database: Session, postId: int, values: PostInput, publish: bool = False) -> Post:
    """Replace a post's content. Its status only changes when publishing.

    Args:
        database: The database session.
        postId: The post ID.
        values: The new content.
        publish: Whether to also publish the post.

    Returns:
        The stored post.

    Raises:
        NotFoundError: If there is no such post.
        ConflictError: If the chosen slug is taken.
        InvalidInputError: If the chosen slug or a tag has no letters or digits.
    """
    post = fetchPost(database, postId)
    with database.no_autoflush:
        applyInput(database, post, values, post.author_name)
    if publish:
        markPublished(post)
    return savePost(database, post)


def publishPost(database: Session, postId: int) -> Post:
    """Make a post visible to readers.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The published post.

    Raises:
        NotFoundError: If there is no such post.
    """
    post = fetchPost(database, postId)
    markPublished(post)
    return savePost(database, post)


def unpublishPost(database: Session, postId: int) -> Post:
    """Turn a published post back into a draft. Its comments are kept.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The draft.

    Raises:
        NotFoundError: If there is no such post.
    """
    post = fetchPost(database, postId)
    post.status = PostStatus.draft.value
    return savePost(database, post)


def deletePost(database: Session, postId: int) -> None:
    """Delete a post and its comments permanently.

    Args:
        database: The database session.
        postId: The post ID.

    Raises:
        NotFoundError: If there is no such post.
    """
    database.delete(fetchPost(database, postId))
    database.commit()


def markPublished(post: Post) -> None:
    """Set a post to published and keep its first publish date.

    Args:
        post: The post to change.
    """
    post.status = PostStatus.published.value
    if post.published_at is None:
        post.published_at = datetime.now(UTC)


def applyInput(database: Session, post: Post, values: PostInput, defaultAuthor: str | None) -> None:
    """Copy validated input onto a post.

    Args:
        database: The database session.
        post: The post to change.
        values: The new content.
        defaultAuthor: The author name to use when none is entered.

    Raises:
        ConflictError: If the chosen slug is taken.
        InvalidInputError: If the chosen slug or a tag has no letters or digits.
    """
    post.slug = chooseSlug(database, post, values)
    post.title = values.title
    post.content = values.content
    post.summary = values.summary
    post.cover_image = values.cover_image
    post.author_name = values.author_name or defaultAuthor
    namesBySlug = {createSlug(name): name for name in values.tags}
    if "" in namesBySlug:
        raise InvalidInputError("Each tag needs at least one letter or digit.")
    post.tags = postRepository.saveTags(database, namesBySlug)


def chooseSlug(database: Session, post: Post, values: PostInput) -> str:
    """Pick a post's web address part.

    An entered slug is used as it is. Otherwise an existing post keeps its
    slug, so links don't break, and a new post gets one from its title.

    Args:
        database: The database session.
        post: The post being saved.
        values: The entered values.

    Returns:
        A slug that no other post uses.

    Raises:
        ConflictError: If the entered slug is taken.
        InvalidInputError: If the entered slug has no letters or digits.
    """
    if values.slug:
        slug = createSlug(values.slug)
        if not slug:
            raise InvalidInputError("The web address needs at least one letter or digit.")
        if postRepository.isSlugTaken(database, slug, post.id):
            raise ConflictError(SLUG_TAKEN_MESSAGE)
        return slug
    if post.slug:
        return post.slug
    base = createSlug(values.title) or "post"
    slug, number = base, 2
    while postRepository.isSlugTaken(database, slug, post.id):
        slug, number = f"{base}-{number}", number + 1
    return slug


def savePost(database: Session, post: Post) -> Post:
    """Write a changed post to the database.

    Args:
        database: The database session.
        post: The post to save.

    Returns:
        The post with its generated values.

    Raises:
        ConflictError: If someone else took the slug a moment earlier.
    """
    try:
        database.commit()
    except IntegrityError as error:
        database.rollback()
        raise ConflictError(SLUG_TAKEN_MESSAGE) from error
    database.refresh(post)
    return post
