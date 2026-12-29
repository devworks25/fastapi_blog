"""Database queries for posts and tags."""

from sqlalchemy import Select, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..db.models import Post, PostStatus, Tag, post_tags


def filterPosts(status: PostStatus | None, tagSlug: str, search: str) -> Select[tuple[Post]]:
    """Build the query shared by every post list.

    Args:
        status: Only posts with this status, or None for all.
        tagSlug: Only posts with this tag, or an empty string.
        search: Words to look for in the title, summary and content, or an empty string.

    Returns:
        The unsorted query.
    """
    query = select(Post)
    if status:
        query = query.where(Post.status == status.value)
    if tagSlug:
        query = query.where(Post.tags.any(Tag.slug == tagSlug))
    if search:
        query = query.where(
            or_(*(column.icontains(search, autoescape=True) for column in (Post.title, Post.summary, Post.content)))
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
    query = filterPosts(status, tagSlug, search)
    total = database.scalar(select(func.count()).select_from(query.subquery())) or 0
    newestFirst = Post.published_at if status == PostStatus.published else Post.updated_at
    posts = database.scalars(query.order_by(newestFirst.desc(), Post.id.desc()).offset(offset).limit(limit)).all()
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
    ownerId = database.scalar(select(Post.id).where(Post.slug == slug))
    return ownerId is not None and ownerId != exceptPostId


def saveTags(database: Session, namesBySlug: dict[str, str]) -> list[Tag]:
    """Find the given tags and create the missing ones.

    Args:
        database: The database session.
        namesBySlug: Tag names by slug.

    Returns:
        The stored tags.
    """
    if not namesBySlug:
        return []
    rows = [{"slug": slug, "name": name} for slug, name in sorted(namesBySlug.items())]
    database.execute(insert(Tag).values(rows).on_conflict_do_nothing(index_elements=["slug"]))
    return list(database.scalars(select(Tag).where(Tag.slug.in_(namesBySlug)).order_by(Tag.name)).all())


def listPublishedTags(database: Session) -> list[tuple[Tag, int]]:
    """List tags that readers can use, the most used first.

    Args:
        database: The database session.

    Returns:
        Each tag with its number of published posts.
    """
    count = func.count(Post.id)
    query = (
        select(Tag, count)
        .join(post_tags, post_tags.c.tag_id == Tag.id)
        .join(Post, Post.id == post_tags.c.post_id)
        .where(Post.status == PostStatus.published.value)
        .group_by(Tag.id)
        .order_by(count.desc(), Tag.name)
    )
    return [(tag, postCount) for tag, postCount in database.execute(query).all()]
