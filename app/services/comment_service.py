"""Rules for writing, deleting and moderating comments."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import NotAllowedError, NotFoundError
from app.models import Account, Comment
from app.repositories.comment_repo import CommentRepository
from app.schemas.comment import (
    AdminCommentResponse,
    CommentInput,
    CommentListResponse,
    CommentResponse,
)
from app.services.post_service import PostService


class CommentService:
    """Reads, writes and moderates comments."""

    def __init__(self, session: AsyncSession) -> None:
        """Create the repository and the post service that this service needs.

        Args:
            session: The database session.
        """
        self.commentRepository = CommentRepository(session)
        self.postService = PostService(session)

    async def listVisibleComments(self, slug: str) -> list[CommentResponse]:
        """List the comments readers can see on a published post.

        Args:
            slug: The post's web address part.

        Returns:
            The comments, oldest first.

        Raises:
            NotFoundError: If the post doesn't exist or is a draft.
        """
        post = await self.postService.findPublishedPost(slug)
        comments = await self.commentRepository.getVisibleComments(post.id)
        return [CommentResponse.model_validate(comment) for comment in comments]

    async def listAllComments(self, page: int, pageSize: int) -> CommentListResponse:
        """Read one page of all comments for moderation.

        Args:
            page: The page number, starting at 1.
            pageSize: Comments per page.

        Returns:
            The comments, newest first, and the total number.
        """
        query = self.commentRepository.buildModerationQuery()
        comments = await self.commentRepository.getPage(query, offset=(page - 1) * pageSize, limit=pageSize)
        total = await self.commentRepository.count(query)
        responses = [AdminCommentResponse.model_validate(comment) for comment in comments]
        return CommentListResponse(data=responses, total=total, page=page, page_size=pageSize)

    async def createComment(self, account: Account, slug: str, commentInput: CommentInput) -> CommentResponse:
        """Add a comment to a published post.

        Args:
            account: The signed-in blog user.
            slug: The post's web address part.
            commentInput: The comment text.

        Returns:
            The stored comment.

        Raises:
            NotFoundError: If the post doesn't exist or is a draft.
        """
        post = await self.postService.findPublishedPost(slug)
        comment = await self.commentRepository.create(
            post_id=post.id, account_id=account.id, body=commentInput.body
        )
        return CommentResponse.model_validate(comment)

    async def deleteOwnComment(self, account: Account, commentId: int) -> None:
        """Delete a comment that the person wrote.

        Args:
            account: The signed-in blog user.
            commentId: The comment ID.

        Raises:
            NotFoundError: If there is no such comment.
            NotAllowedError: If someone else wrote it.
        """
        comment = await self.findComment(commentId)
        if comment.account_id != account.id:
            raise NotAllowedError("You can only delete your own comments.")
        await self.commentRepository.delete(comment)

    async def setCommentHidden(self, commentId: int, isHidden: bool) -> AdminCommentResponse:
        """Hide a comment from readers, or show it again.

        Args:
            commentId: The comment ID.
            isHidden: True to hide, False to show.

        Returns:
            The changed comment.

        Raises:
            NotFoundError: If there is no such comment.
        """
        comment = await self.findComment(commentId)
        comment = await self.commentRepository.update(comment, is_hidden=isHidden)
        return AdminCommentResponse.model_validate(comment)

    async def findComment(self, commentId: int) -> Comment:
        """Find a comment that must exist.

        Args:
            commentId: The comment ID.

        Returns:
            The comment from the database.

        Raises:
            NotFoundError: If there is no such comment.
        """
        comment = await self.commentRepository.getById(commentId)
        if comment is None:
            raise NotFoundError("This comment doesn't exist.")
        return comment
