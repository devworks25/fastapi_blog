"""Database queries for posts and tags."""

from sqlalchemy import Select, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.model.models import Post, PostStatus, Tag, post_tags


def buildPostQuery(status: PostStatus | None, tagSlug: str, search: str) -> Select[tuple[Post]]:
    """Build the query shared by every post list.

    Args:
        status: Only posts with this status, or None for all.
        tagSlug: Only posts with this tag, or an empty string.
        search: Words to look for in the title, summary and content, or an empty string.

    Returns:
        The unsorted query.
    """
    query = select(Post)
    if status is not None:
        query = query.where(Post.status == status.value)
    if tagSlug != "":
        query = query.where(Post.tags.any(Tag.slug == tagSlug))
    if search != "":
        # icontains ignores upper and lower case. autoescape treats % and _ as normal text.
        query = query.where(
            or_(
                Post.title.icontains(search, autoescape=True),
                Post.summary.icontains(search, autoescape=True),
                Post.content.icontains(search, autoescape=True),
            )
        )
    return query


def listPosts(
    database: Session, status: PostStatus | None, tagSlug: str, search: str, offset: int, limit: int
) -> tuple[list[Post], int]:
    """Read one page of posts, newest first.

    Args:
        database: The database session.
        status: Only posts with this status, or None for all.
        tagSlug: Only posts with this tag, or an empty string.
        search: Words to look for, or an empty string.
        offset: How many posts to skip.
        limit: How many posts to return.

    Returns:
        The posts and the total number of matches.
    """
    query = buildPostQuery(status, tagSlug, search)
    total = database.scalar(select(func.count()).select_from(query.subquery())) or 0
    if status == PostStatus.published:
        query = query.order_by(Post.published_at.desc(), Post.id.desc())
    else:
        query = query.order_by(Post.updated_at.desc(), Post.id.desc())
    posts = database.scalars(query.offset(offset).limit(limit)).all()
    return list(posts), total


def findPostBySlug(database: Session, slug: str) -> Post | None:
    """Find a post by its web address part.

    Args:
        database: The database session.
        slug: The slug.

    Returns:
        The post, or None.
    """
    return database.scalar(select(Post).where(Post.slug == slug))


def findPostById(database: Session, postId: int) -> Post | None:
    """Find a post by its ID.

    Args:
        database: The database session.
        postId: The post ID.

    Returns:
        The post, or None.
    """
    return database.get(Post, postId)


def isSlugTaken(database: Session, slug: str, exceptPostId: int | None) -> bool:
    """Tell whether another post already uses a slug.

    Args:
        database: The database session.
        slug: The slug to check.
        exceptPostId: The post being edited, which may keep its own slug.

    Returns:
        True when a different post has this slug.
    """
    postId = database.scalar(select(Post.id).where(Post.slug == slug))
    return postId is not None and postId != exceptPostId


def saveTags(database: Session, tagNamesBySlug: dict[str, str]) -> list[Tag]:
    """Find the given tags and create the missing ones.

    Args:
        database: The database session.
        tagNamesBySlug: Tag names by slug.

    Returns:
        The stored tags.
    """
    # Sorting gives every request the same order, so two requests can't block each other.
    for slug in sorted(tagNamesBySlug):
        command = insert(Tag).values(slug=slug, name=tagNamesBySlug[slug])
        database.execute(command.on_conflict_do_nothing(index_elements=["slug"]))
    query = select(Tag).where(Tag.slug.in_(tagNamesBySlug)).order_by(Tag.name)
    return list(database.scalars(query).all())


def listPublishedTags(database: Session) -> list[tuple[Tag, int]]:
    """List tags that readers can use, the most used first.

    Args:
        database: The database session.

    Returns:
        Each tag with its number of published posts.
    """
    postCount = func.count(Post.id)
    query = (
        select(Tag, postCount)
        .join(post_tags, post_tags.c.tag_id == Tag.id)
        .join(Post, Post.id == post_tags.c.post_id)
        .where(Post.status == PostStatus.published.value)
        .group_by(Tag.id)
        .order_by(postCount.desc(), Tag.name)
    )
    tagsWithCounts = []
    for tag, numberOfPosts in database.execute(query).all():
        tagsWithCounts.append((tag, numberOfPosts))
    return tagsWithCounts
