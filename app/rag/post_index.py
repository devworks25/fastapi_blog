"""Makes the published posts searchable for the chat assistant."""

import asyncio
import logging

from fastapi.concurrency import run_in_threadpool
from langchain_core.documents import Document
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import getSettings
from app.post.models import Post
from app.post.repository import PostRepository
from app.rag.vector_store import (
    createEmbeddings,
    createTables,
    openConnection,
    searchTable,
    splitDocuments,
)

# Only one request at a time compares the index with the database.
updateLock = asyncio.Lock()
logger = logging.getLogger(__name__)


def describeVersion(post: Post) -> str:
    """Name the state of a post, to notice when it must be embedded again.

    Args:
        post: The post, or a row with its updated_at.

    Returns:
        The time of the last change, the embedding model and the website, which is in the link.
    """
    settings = getSettings()
    return f"{post.updated_at.isoformat()} {settings.openai_embedding_model} {settings.website_url}"


def removeOutdatedPosts(currentVersions: dict[int, str]) -> set[int]:
    """Delete everything from the index that isn't a published post in its current version.

    Args:
        currentVersions: The version of each published post, by its ID.

    Returns:
        The IDs of the posts that are still in the index.
    """
    indexedPostIds = set()
    with openConnection() as connection:
        savedPosts = connection.execute("SELECT DISTINCT post_id, version FROM post_chunks").fetchall()
        for post in savedPosts:
            if currentVersions.get(post["post_id"]) == post["version"]:
                indexedPostIds.add(post["post_id"])
            else:
                connection.execute("DELETE FROM post_chunks WHERE post_id = %s", [post["post_id"]])
    return indexedPostIds


def addPost(post: Post) -> None:
    """Split a post into pieces and add them to the index.

    Args:
        post: The published post.
    """
    link = f"{getSettings().website_url}/posts/{post.slug}"
    chunks = splitDocuments([Document(page_content=post.content)])
    # A piece from the middle of a post is easier to find when it names the subject.
    texts = [f"{post.title}\n\n{chunk.page_content}" for chunk in chunks]
    embeddings = createEmbeddings(texts)
    with openConnection() as connection:
        for number, text in enumerate(texts):
            connection.execute(
                """
                INSERT INTO post_chunks
                    (post_id, chunk_number, title, author, link, content, version, embedding)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                [
                    post.id,
                    number,
                    post.title,
                    post.author_name,
                    link,
                    text,
                    describeVersion(post),
                    embeddings[number],
                ],
            )


def findPostExcerpts(query: str) -> list[Document]:
    """Find the pieces of the published posts closest to a question.

    Args:
        query: The question.

    Returns:
        Up to four pieces within the allowed distance.
    """
    return searchTable("post_chunks", query)


class PostIndexService:
    """Keeps the index of the posts in step with the database."""

    def __init__(self, session: AsyncSession) -> None:
        """Create the repository that this service needs.

        Args:
            session: The database session.
        """
        self.postRepository = PostRepository(session)

    async def updateIndex(self) -> None:
        """Remove posts that aren't public any more, and embed new and changed ones.

        This runs before every answer instead of after every change to a post. So a
        problem with the embeddings can't stop anyone from saving or publishing a post.
        """
        async with updateLock:
            currentVersions = {}
            for row in await self.postRepository.getPublishedVersions():
                currentVersions[row.id] = describeVersion(row)
            await run_in_threadpool(createTables)
            indexedPostIds = await run_in_threadpool(removeOutdatedPosts, currentVersions)
            missingPostIds = currentVersions.keys() - indexedPostIds
            if not missingPostIds:
                return
            for post in await self.postRepository.getPublishedByIds(missingPostIds):
                try:
                    await run_in_threadpool(addPost, post)
                except Exception:
                    # The assistant answers without this post. The next question tries again.
                    logger.exception("Could not embed post %s", post.id)
