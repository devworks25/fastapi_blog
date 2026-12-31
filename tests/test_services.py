"""Services and sessions without the API, as the business rules can be tested on their own."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.account.models import Account
from app.account.repository import AccountRepository
from app.core.config import getSettings
from app.core.database import DatabaseSessionManager
from app.core.exceptions import ConflictError
from app.repositories.tag_repo import TagRepository
from app.schemas.post import NewPostInput
from app.services.post_service import PostService


async def createAuthor(session: AsyncSession) -> Account:
    """Store an administrator who can write posts.

    Args:
        session: The database session.

    Returns:
        The administrator's account.
    """
    return await AccountRepository(session).createOrUpdate("admin", "issuer", "adm1", "a@example.com", "Asha")


async def testPostServiceWorksWithoutTheApi(database: AsyncSession) -> None:
    """The service creates a post and refuses a second one with the same address."""
    postService = PostService(database)
    author = await createAuthor(database)
    newPost = NewPostInput(title="Hello World", content="Text", slug="hello", tags=["Python"], publish=True)
    post = await postService.createPost(author, newPost)
    assert (post.slug, post.author_name, post.tags[0].slug) == ("hello", "Asha", "python")
    assert (await postService.getPublishedPost("hello")).id == post.id
    with pytest.raises(ConflictError):
        await postService.createPost(author, newPost)


async def testSlugRaceIsAConflict(database: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    """When two requests take one address at the same moment, the database stops the second."""
    postService = PostService(database)
    author = await createAuthor(database)
    newPost = NewPostInput(title="Hello World", content="Text", slug="hello")
    await postService.createPost(author, newPost)

    async def findNothing(slug: str, exceptPostId: int | None) -> bool:
        """Act as if the other request hadn't saved its post yet.

        Args:
            slug: The slug to check.
            exceptPostId: The post being edited.

        Returns:
            Always False.
        """
        return False

    monkeypatch.setattr(postService.postRepository, "isSlugTaken", findNothing)
    with pytest.raises(ConflictError):
        await postService.createPost(author, newPost)
    # In a request the session does this by itself, because the error reaches it.
    await database.rollback()


async def testFailedWorkIsUndone(emptyDatabase: None) -> None:
    """A session saves everything at the end, or nothing after an error."""
    manager = DatabaseSessionManager()
    manager.open(getSettings())
    with pytest.raises(ValueError, match="stop"):
        async with manager.session() as session:
            await TagRepository(session).create(name="Lost", slug="lost")
            raise ValueError("stop")
    async with manager.session() as session:
        await TagRepository(session).create(name="Kept", slug="kept")
    async with manager.session() as session:
        tag = await TagRepository(session).getById(2)
    await manager.close()
    assert tag is not None and tag.slug == "kept"


async def testClosedSessionManagerIsReported() -> None:
    """Using the database before the application has started gives a clear error."""
    with pytest.raises(RuntimeError, match="isn't open"):
        async with DatabaseSessionManager().session():
            pass
