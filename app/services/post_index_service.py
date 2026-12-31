"""Makes the published posts searchable for the chat assistant."""

import asyncio
import logging
from functools import lru_cache

from fastapi.concurrency import run_in_threadpool
from langchain_chroma import Chroma
from langchain_core.documents import Document
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import getSettings
from app.models import Post
from app.repositories.post_repo import PostRepository
from app.services.faq_service import openStore, searchStore, splitDocuments

POST_COLLECTION = "blog_posts"
# Only one request at a time compares the index with the database.
updateLock = asyncio.Lock()
logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def openPostStore() -> Chroma:
    """Open the index of the posts. It is separate from the index of the documents.

    Returns:
        The searchable store.
    """
    return openStore(POST_COLLECTION)


def describeVersion(post: Post) -> str:
    """Name the state of a post, to notice when it must be embedded again.

    Args:
        post: The post, or a row with its updated_at.

    Returns:
        The time of the last change and the embedding model.
    """
    return f"{post.updated_at.isoformat()} {getSettings().openai_embedding_model}"


def removeOutdatedPosts(currentVersions: dict[int, str]) -> set[int]:
    """Delete everything from the index that isn't a published post in its current version.

    Args:
        currentVersions: The version of each published post, by its ID.

    Returns:
        The IDs of the posts that are still in the index.
    """
    store = openPostStore()
    savedChunks = store.get(include=["metadatas"])
    outdatedChunkIds = []
    indexedPostIds = set()
    for chunkId, metadata in zip(savedChunks["ids"], savedChunks["metadatas"], strict=True):
        if currentVersions.get(metadata["post_id"]) == metadata["version"]:
            indexedPostIds.add(metadata["post_id"])
        else:
            outdatedChunkIds.append(chunkId)
    if outdatedChunkIds:
        store.delete(ids=outdatedChunkIds)
    return indexedPostIds


def addPost(post: Post) -> None:
    """Split a post into pieces and add them to the index.

    Args:
        post: The published post.
    """
    metadata = {
        "post_id": post.id,
        "version": describeVersion(post),
        "title": post.title,
        "slug": post.slug,
    }
    chunks = splitDocuments([Document(page_content=post.content, metadata=metadata)])
    for chunk in chunks:
        # A piece from the middle of a post is easier to find when it names the subject.
        chunk.page_content = f"{post.title}\n\n{chunk.page_content}"
    chunkIds = [f"{post.id}-{position}" for position in range(len(chunks))]
    openPostStore().add_documents(chunks, ids=chunkIds)


def findPostExcerpts(query: str) -> list[Document]:
    """Find the pieces of the published posts closest to a question.

    Args:
        query: The question.

    Returns:
        Up to four pieces within the allowed distance.
    """
    return searchStore(openPostStore(), query)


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
