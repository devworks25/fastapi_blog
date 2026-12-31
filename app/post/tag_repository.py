"""Database queries for tags."""

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.repository import BaseRepository
from app.post.models import Post, PostStatus, Tag, post_tags


class TagRepository(BaseRepository[Tag]):
    """Reads and writes tags."""

    def __init__(self, session: AsyncSession) -> None:
        """Connect the repository to a session.

        Args:
            session: The database session.
        """
        super().__init__(Tag, session)

    async def getOrCreateTags(self, tagNamesBySlug: dict[str, str]) -> list[Tag]:
        """Find the given tags and create the missing ones.

        Args:
            tagNamesBySlug: Tag names by slug.

        Returns:
            The stored tags.
        """
        # Sorting gives every request the same order, so two requests can't block each other.
        for slug in sorted(tagNamesBySlug):
            command = insert(Tag).values(slug=slug, name=tagNamesBySlug[slug])
            await self.session.execute(command.on_conflict_do_nothing(index_elements=["slug"]))
        query = select(Tag).where(Tag.slug.in_(tagNamesBySlug)).order_by(Tag.name)
        tags = await self.session.scalars(query)
        return list(tags.all())

    async def getPublishedTags(self) -> list[tuple[Tag, int]]:
        """List tags that readers can use, the most used first.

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
        rows = await self.session.execute(query)
        return [(tag, numberOfPosts) for tag, numberOfPosts in rows.all()]
