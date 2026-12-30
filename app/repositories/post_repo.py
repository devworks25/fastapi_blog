"""Database queries for posts."""

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Post, PostStatus, Tag
from app.repositories.base import BaseRepository


class PostRepository(BaseRepository[Post]):
    """Reads and writes posts."""

    def __init__(self, session: AsyncSession) -> None:
        """Connect the repository to a session.

        Args:
            session: The database session.
        """
        super().__init__(Post, session)

    async def getBySlug(self, slug: str) -> Post | None:
        """Find a post by its web address part.

        Args:
            slug: The slug.

        Returns:
            The post, or None.
        """
        return await self.session.scalar(select(Post).where(Post.slug == slug))

    async def isSlugTaken(self, slug: str, exceptPostId: int | None) -> bool:
        """Tell whether another post already uses a slug.

        Args:
            slug: The slug to check.
            exceptPostId: The post being edited, which may keep its own slug.

        Returns:
            True when a different post has this slug.
        """
        postId = await self.session.scalar(select(Post.id).where(Post.slug == slug))
        return postId is not None and postId != exceptPostId

    def buildListQuery(self, status: PostStatus | None, tagSlug: str, search: str) -> Select[tuple[Post]]:
        """Build the query for a list of posts, newest first.

        Args:
            status: Only posts with this status, or None for all.
            tagSlug: Only posts with this tag, or an empty string.
            search: Words to look for in the title, summary and content, or an empty string.

        Returns:
            The sorted query, for getPage and count.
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
        if status == PostStatus.published:
            return query.order_by(Post.published_at.desc(), Post.id.desc())
        return query.order_by(Post.updated_at.desc(), Post.id.desc())

    def buildOwnPostsQuery(self, accountId: int) -> Select[tuple[Post]]:
        """Build the query for the posts that one account wrote, last edited first.

        Args:
            accountId: The account ID of the writer.

        Returns:
            The sorted query, for getPage and count.
        """
        return (
            select(Post)
            .where(Post.author_account_id == accountId)
            .order_by(Post.updated_at.desc(), Post.id.desc())
        )
