"""Rules for reading, writing and publishing posts."""

import re
import unicodedata
from datetime import UTC, datetime

from sqlalchemy import Select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.account.models import Account
from app.core.exceptions import ConflictError, InvalidInputError, NotFoundError
from app.models import Post, PostStatus, Tag
from app.repositories.post_repo import PostRepository
from app.repositories.tag_repo import TagRepository
from app.schemas.post import (
    NewPostInput,
    PostInput,
    PostListResponse,
    PostResponse,
    PostSummaryResponse,
    TagWithCountResponse,
)

# A slug is the readable part of a post's web address, such as "my-first-post".
MAX_SLUG_LENGTH = 180
# With True, posts by blog users stay drafts until an administrator publishes them, and
# changing a published post hides it until the next approval. With False, they go public at once.
USER_POSTS_NEED_APPROVAL = True
SLUG_TAKEN_MESSAGE = "Another post already uses this web address. Choose a different one."


class PostService:
    """Reads, writes and publishes posts."""

    def __init__(self, session: AsyncSession) -> None:
        """Create the repositories that this service needs.

        Args:
            session: The database session.
        """
        self.postRepository = PostRepository(session)
        self.tagRepository = TagRepository(session)

    async def listPublishedPosts(
        self, page: int, pageSize: int, tagSlug: str = "", search: str = ""
    ) -> PostListResponse:
        """Read one page of the posts that readers can see.

        Args:
            page: The page number, starting at 1.
            pageSize: Posts per page.
            tagSlug: Only posts with this tag, or an empty string.
            search: Words to look for, or an empty string.

        Returns:
            The posts, newest first, and the total number of matches.
        """
        return await self.readPostPage(page, pageSize, PostStatus.published, tagSlug, search)

    async def listAllPosts(
        self, page: int, pageSize: int, status: PostStatus | None = None, search: str = ""
    ) -> PostListResponse:
        """Read one page of posts for administrators, drafts included.

        Args:
            page: The page number, starting at 1.
            pageSize: Posts per page.
            status: Only posts with this status, or None for all.
            search: Words to look for, or an empty string.

        Returns:
            The posts, last edited first, and the total number of matches.
        """
        return await self.readPostPage(page, pageSize, status, "", search)

    async def readPostPage(
        self, page: int, pageSize: int, status: PostStatus | None, tagSlug: str, search: str
    ) -> PostListResponse:
        """Read one page of posts and count all matches.

        Args:
            page: The page number, starting at 1.
            pageSize: Posts per page.
            status: Only posts with this status, or None for all.
            tagSlug: Only posts with this tag, or an empty string.
            search: Words to look for, or an empty string.

        Returns:
            The page of posts.
        """
        query = self.postRepository.buildListQuery(status, tagSlug, search.strip())
        return await self.readQueryPage(query, page, pageSize)

    async def listOwnPosts(self, account: Account, page: int, pageSize: int) -> PostListResponse:
        """Read one page of the posts that a person wrote, drafts included.

        Args:
            account: The signed-in blog user.
            page: The page number, starting at 1.
            pageSize: Posts per page.

        Returns:
            The posts, last edited first, and the total number.
        """
        query = self.postRepository.buildOwnPostsQuery(account.id)
        return await self.readQueryPage(query, page, pageSize)

    async def readQueryPage(self, query: Select[tuple[Post]], page: int, pageSize: int) -> PostListResponse:
        """Read one page of a query's posts and count all matches.

        Args:
            query: The sorted query for the whole list.
            page: The page number, starting at 1.
            pageSize: Posts per page.

        Returns:
            The page of posts.
        """
        posts = await self.postRepository.getPage(query, offset=(page - 1) * pageSize, limit=pageSize)
        total = await self.postRepository.count(query)
        summaries = [PostSummaryResponse.model_validate(post) for post in posts]
        return PostListResponse(data=summaries, total=total, page=page, page_size=pageSize)

    async def getPublishedPost(self, slug: str) -> PostResponse:
        """Read one post that readers can see.

        Args:
            slug: The post's web address part.

        Returns:
            The published post.

        Raises:
            NotFoundError: If there is no such post or it is a draft.
        """
        post = await self.findPublishedPost(slug)
        return PostResponse.model_validate(post)

    async def getPost(self, postId: int) -> PostResponse:
        """Read any post for an administrator.

        Args:
            postId: The post ID.

        Returns:
            The post, published or not.

        Raises:
            NotFoundError: If there is no such post.
        """
        post = await self.findPost(postId)
        return PostResponse.model_validate(post)

    async def getOwnPost(self, account: Account, postId: int) -> PostResponse:
        """Read a post that the person wrote.

        Args:
            account: The signed-in blog user.
            postId: The post ID.

        Returns:
            The post, published or not.

        Raises:
            NotFoundError: If there is no such post or someone else wrote it.
        """
        post = await self.findOwnPost(account, postId)
        return PostResponse.model_validate(post)

    async def listPublishedTags(self) -> list[TagWithCountResponse]:
        """List the tags readers can browse.

        Returns:
            Each tag with its number of published posts, the most used first.
        """
        tags = []
        for tag, postCount in await self.tagRepository.getPublishedTags():
            tags.append(TagWithCountResponse(name=tag.name, slug=tag.slug, post_count=postCount))
        return tags

    async def createPost(self, author: Account, newPost: NewPostInput) -> PostResponse:
        """Create a post as a draft, or publish it at once.

        Args:
            author: The person writing the post.
            newPost: The post's content.

        Returns:
            The stored post.

        Raises:
            ConflictError: If the chosen slug is taken.
            InvalidInputError: If the chosen slug or a tag has no letters or digits.
        """
        if newPost.slug != "":
            slug = await self.checkChosenSlug(newPost.slug, None)
        else:
            slug = await self.createUnusedSlug(newPost.title)
        tags = await self.findOrCreateTags(newPost.tags)
        try:
            post = await self.postRepository.create(
                title=newPost.title,
                slug=slug,
                summary=newPost.summary,
                content=newPost.content,
                cover_image=newPost.cover_image,
                tags=tags,
                author_account_id=author.id,
                author_name=newPost.author_name or author.display_name,
                status=PostStatus.published.value if newPost.publish else PostStatus.draft.value,
                published_at=datetime.now(UTC) if newPost.publish else None,
            )
        except IntegrityError as error:
            # Another request took the slug a moment earlier.
            raise ConflictError(SLUG_TAKEN_MESSAGE) from error
        return PostResponse.model_validate(post)

    async def updatePost(self, postId: int, postInput: PostInput) -> PostResponse:
        """Replace a post's content. It stays a draft or published, as it was.

        Args:
            postId: The post ID.
            postInput: The new content.

        Returns:
            The stored post.

        Raises:
            NotFoundError: If there is no such post.
            ConflictError: If the chosen slug is taken.
            InvalidInputError: If the chosen slug or a tag has no letters or digits.
        """
        post = await self.findPost(postId)
        # Without a new slug the post keeps its old one, so that links don't break.
        slug = post.slug
        if postInput.slug != "":
            slug = await self.checkChosenSlug(postInput.slug, post.id)
        tags = await self.findOrCreateTags(postInput.tags)
        try:
            post = await self.postRepository.update(
                post,
                title=postInput.title,
                slug=slug,
                summary=postInput.summary,
                content=postInput.content,
                cover_image=postInput.cover_image,
                tags=tags,
                # Without a new author name, the post keeps the one it has.
                author_name=postInput.author_name or post.author_name,
            )
        except IntegrityError as error:
            # Another request took the slug a moment earlier.
            raise ConflictError(SLUG_TAKEN_MESSAGE) from error
        return PostResponse.model_validate(post)

    async def createOwnPost(self, account: Account, postInput: PostInput) -> PostResponse:
        """Create a post by a blog user. It waits for approval if the blog asks for that.

        Args:
            account: The signed-in blog user.
            postInput: The post's content.

        Returns:
            The stored post.

        Raises:
            ConflictError: If the chosen slug is taken.
            InvalidInputError: If the chosen slug or a tag has no letters or digits.
        """
        # Users can't choose the author name, so nobody can write in another person's name.
        content = postInput.model_dump(exclude={"author_name"})
        newPost = NewPostInput(**content, publish=not USER_POSTS_NEED_APPROVAL)
        return await self.createPost(account, newPost)

    async def updateOwnPost(self, account: Account, postId: int, postInput: PostInput) -> PostResponse:
        """Replace the content of a post that the person wrote.

        Args:
            account: The signed-in blog user.
            postId: The post ID.
            postInput: The new content.

        Returns:
            The stored post, which waits for approval again if the blog asks for that.

        Raises:
            NotFoundError: If there is no such post or someone else wrote it.
            ConflictError: If the chosen slug is taken.
            InvalidInputError: If the chosen slug or a tag has no letters or digits.
        """
        await self.findOwnPost(account, postId)
        updatedPost = await self.updatePost(postId, postInput.model_copy(update={"author_name": None}))
        if USER_POSTS_NEED_APPROVAL:
            # Otherwise, someone could get a harmless text approved and then replace it.
            return await self.unpublishPost(postId)
        return updatedPost

    async def publishPost(self, postId: int) -> PostResponse:
        """Make a post visible to readers. It keeps its first publish date.

        Args:
            postId: The post ID.

        Returns:
            The published post.

        Raises:
            NotFoundError: If there is no such post.
        """
        post = await self.findPost(postId)
        publishedAt = post.published_at or datetime.now(UTC)
        post = await self.postRepository.update(
            post, status=PostStatus.published.value, published_at=publishedAt
        )
        return PostResponse.model_validate(post)

    async def unpublishPost(self, postId: int) -> PostResponse:
        """Turn a published post back into a draft. Its comments are kept.

        Args:
            postId: The post ID.

        Returns:
            The draft.

        Raises:
            NotFoundError: If there is no such post.
        """
        post = await self.findPost(postId)
        post = await self.postRepository.update(post, status=PostStatus.draft.value)
        return PostResponse.model_validate(post)

    async def deletePost(self, postId: int) -> None:
        """Delete a post and its comments permanently.

        Args:
            postId: The post ID.

        Raises:
            NotFoundError: If there is no such post.
        """
        post = await self.findPost(postId)
        await self.postRepository.delete(post)

    async def deleteOwnPost(self, account: Account, postId: int) -> None:
        """Delete a post that the person wrote, and its comments, permanently.

        Args:
            account: The signed-in blog user.
            postId: The post ID.

        Raises:
            NotFoundError: If there is no such post or someone else wrote it.
        """
        await self.findOwnPost(account, postId)
        await self.deletePost(postId)

    async def findOwnPost(self, account: Account, postId: int) -> Post:
        """Find a post that the person must have written.

        Someone else's post gives the same answer as a missing one, so that nobody
        learns which drafts exist.

        Args:
            account: The signed-in blog user.
            postId: The post ID.

        Returns:
            The post from the database.

        Raises:
            NotFoundError: If there is no such post or someone else wrote it.
        """
        post = await self.findPost(postId)
        if post.author_account_id != account.id:
            raise NotFoundError("This post doesn't exist.")
        return post

    async def findPost(self, postId: int) -> Post:
        """Find a post that must exist.

        Args:
            postId: The post ID.

        Returns:
            The post from the database.

        Raises:
            NotFoundError: If there is no such post.
        """
        post = await self.postRepository.getById(postId)
        if post is None:
            raise NotFoundError("This post doesn't exist.")
        return post

    async def findPublishedPost(self, slug: str) -> Post:
        """Find a post that readers must be able to see.

        Args:
            slug: The post's web address part.

        Returns:
            The post from the database.

        Raises:
            NotFoundError: If there is no such post or it is a draft.
        """
        post = await self.postRepository.getBySlug(slug)
        if post is None or post.status != PostStatus.published:
            raise NotFoundError("This post doesn't exist or isn't published.")
        return post

    async def findOrCreateTags(self, tagNames: list[str]) -> list[Tag]:
        """Find the tags with these names and create the missing ones.

        Args:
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
        return await self.tagRepository.getOrCreateTags(tagNamesBySlug)

    async def checkChosenSlug(self, chosenSlug: str, postId: int | None) -> str:
        """Check a slug that the writer entered.

        Args:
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
        if await self.postRepository.isSlugTaken(slug, postId):
            raise ConflictError(SLUG_TAKEN_MESSAGE)
        return slug

    async def createUnusedSlug(self, title: str) -> str:
        """Make a slug from a title, with a number at the end if it is taken.

        Args:
            title: The title of a new post.

        Returns:
            A slug that no other post uses.
        """
        titleSlug = createSlug(title) or "post"
        slug = titleSlug
        number = 2
        while await self.postRepository.isSlugTaken(slug, None):
            slug = f"{titleSlug}-{number}"
            number += 1
        return slug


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
