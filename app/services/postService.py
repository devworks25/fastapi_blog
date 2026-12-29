"""Rules for reading, writing and publishing posts."""

import re
import unicodedata
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import ConflictError, InvalidInputError, NotFoundError
from app.model.models import Account, Post, PostStatus, Tag
from app.model.schemas import PostInput
from app.repository import postRepository

# A slug is the readable part of a post's web address, such as "my-first-post".
MAX_SLUG_LENGTH = 180
SLUG_TAKEN_MESSAGE = "Another post already uses this web address. Choose a different one."


def fetchPublishedPosts(
    database: Session, page: int, pageSize: int, tagSlug: str = "", search: str = ""
) -> tuple[list[Post], int]:
    """Read one page of the posts that readers can see.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        pageSize: Posts per page.
        tagSlug: Only posts with this tag, or an empty string.
        search: Words to look for, or an empty string.

    Returns:
        The posts, newest first, and the total number of matches.
    """
    postsToSkip = (page - 1) * pageSize
    return postRepository.listPosts(
        database, PostStatus.published, tagSlug, search.strip(), postsToSkip, pageSize
    )


def fetchAllPosts(
    database: Session, page: int, pageSize: int, status: PostStatus | None = None, search: str = ""
) -> tuple[list[Post], int]:
    """Read one page of posts for administrators, drafts included.

    Args:
        database: The database session.
        page: The page number, starting at 1.
        pageSize: Posts per page.
        status: Only posts with this status, or None for all.
        search: Words to look for, or an empty string.

    Returns:
        The posts, last edited first, and the total number of matches.
    """
    postsToSkip = (page - 1) * pageSize
    return postRepository.listPosts(database, status, "", search.strip(), postsToSkip, pageSize)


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


def createPost(database: Session, author: Account, postInput: PostInput, publish: bool) -> Post:
    """Create a post as a draft, or publish it at once.

    Args:
        database: The database session.
        author: The administrator writing the post.
        postInput: The post's content.
        publish: Whether readers should see it immediately.

    Returns:
        The stored post.

    Raises:
        ConflictError: If the chosen slug is taken.
        InvalidInputError: If the chosen slug or a tag has no letters or digits.
    """
    post = Post(author_account_id=author.id, author_name=author.display_name, status=PostStatus.draft.value)
    if postInput.slug != "":
        post.slug = checkChosenSlug(database, postInput.slug, None)
    else:
        post.slug = createUnusedSlug(database, postInput.title)
    copyInputToPost(database, postInput, post)
    if publish:
        markAsPublished(post)
    database.add(post)
    return savePost(database, post)


def updatePost(database: Session, postId: int, postInput: PostInput) -> Post:
    """Replace a post's content. It stays a draft or published, as it was.

    Args:
        database: The database session.
        postId: The post ID.
        postInput: The new content.

    Returns:
        The stored post.

    Raises:
        NotFoundError: If there is no such post.
        ConflictError: If the chosen slug is taken.
        InvalidInputError: If the chosen slug or a tag has no letters or digits.
    """
    post = fetchPost(database, postId)
    copyInputToPost(database, postInput, post)
    # Without a new slug the post keeps its old one, so that links don't break.
    if postInput.slug != "":
        post.slug = checkChosenSlug(database, postInput.slug, post.id)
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
    markAsPublished(post)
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
    post = fetchPost(database, postId)
    database.delete(post)
    database.commit()


def markAsPublished(post: Post) -> None:
    """Set a post to published and keep its first publish date.

    Args:
        post: The post to change.
    """
    post.status = PostStatus.published.value
    if post.published_at is None:
        post.published_at = datetime.now(UTC)


def copyInputToPost(database: Session, postInput: PostInput, post: Post) -> None:
    """Copy the entered values to a post.

    Args:
        database: The database session.
        postInput: The entered values.
        post: The post to change.

    Raises:
        InvalidInputError: If a tag has no letters or digits.
    """
    post.tags = findOrCreateTags(database, postInput.tags)
    post.title = postInput.title
    post.content = postInput.content
    post.summary = postInput.summary
    post.cover_image = postInput.cover_image
    # Without a new author name, the post keeps the one it has.
    if postInput.author_name:
        post.author_name = postInput.author_name


def findOrCreateTags(database: Session, tagNames: list[str]) -> list[Tag]:
    """Find the tags with these names and create the missing ones.

    Args:
        database: The database session.
        tagNames: The entered tag names.

    Returns:
        The stored tags.

    Raises:
        InvalidInputError: If a name has no letters or digits.
    """
    tagNamesBySlug = {}
    for tagName in tagNames:
        tagSlug = createSlug(tagName)
        if tagSlug == "":
            raise InvalidInputError("Each tag needs at least one letter or digit.")
        tagNamesBySlug[tagSlug] = tagName
    return postRepository.saveTags(database, tagNamesBySlug)


def checkChosenSlug(database: Session, chosenSlug: str, postId: int | None) -> str:
    """Check a slug that the administrator entered.

    Args:
        database: The database session.
        chosenSlug: The entered slug.
        postId: The post being edited, or None for a new post.

    Returns:
        The slug in its tidy form.

    Raises:
        ConflictError: If another post uses the slug.
        InvalidInputError: If the slug has no letters or digits.
    """
    slug = createSlug(chosenSlug)
    if slug == "":
        raise InvalidInputError("The web address needs at least one letter or digit.")
    if postRepository.isSlugTaken(database, slug, postId):
        raise ConflictError(SLUG_TAKEN_MESSAGE)
    return slug


def createUnusedSlug(database: Session, title: str) -> str:
    """Make a slug from a title, with a number at the end if it is taken.

    Args:
        database: The database session.
        title: The title of a new post.

    Returns:
        A slug that no other post uses.
    """
    titleSlug = createSlug(title) or "post"
    slug = titleSlug
    number = 2
    while postRepository.isSlugTaken(database, slug, None):
        slug = f"{titleSlug}-{number}"
        number += 1
    return slug


def savePost(database: Session, post: Post) -> Post:
    """Write a post to the database.

    Args:
        database: The database session.
        post: The post to save.

    Returns:
        The stored post with its ID and dates.

    Raises:
        ConflictError: If another request took the slug a moment earlier.
    """
    try:
        database.commit()
    except IntegrityError as error:
        database.rollback()
        raise ConflictError(SLUG_TAKEN_MESSAGE) from error
    database.refresh(post)
    return post


def createSlug(text: str) -> str:
    """Turn a title into a readable part of a web address, called a slug.

    For example, "Hello, World!" becomes "hello-world".

    Args:
        text: A title or tag name in any language.

    Returns:
        Lowercase words joined by hyphens. Empty if the text has no letters or digits.
    """
    # Remove accents, so that "Café" becomes "cafe".
    plainText = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    slug = joinWords(plainText, r"[^a-z0-9]+")
    if slug != "":
        return slug
    # The title has no Latin letters. Keep the letters of its own language.
    return joinWords(replaceSymbols(text), r"-+")


def joinWords(text: str, separatorPattern: str) -> str:
    """Join the words of a text with single hyphens.

    Args:
        text: The text.
        separatorPattern: A regular expression for what stands between words.

    Returns:
        The joined words in lowercase, shortened to the maximum length.
    """
    joinedText = re.sub(separatorPattern, "-", text.lower())
    return joinedText[:MAX_SLUG_LENGTH].strip("-")


def replaceSymbols(text: str) -> str:
    """Replace everything that is not a letter or digit with a hyphen.

    Args:
        text: Text in any language.

    Returns:
        The text with hyphens in place of spaces and symbols.
    """
    result = ""
    for character in text:
        # Unicode categories starting with L, M and N are letters, accents and numbers.
        isLetterOrDigit = unicodedata.category(character)[0] in "LMN"
        result += character if isLetterOrDigit else "-"
    return result
