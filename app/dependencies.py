"""Prepares the services of posts, comments and images for an endpoint."""

from app.core.config import getSettings
from app.core.database import DatabaseSession
from app.services.comment_service import CommentService
from app.services.image_service import ImageService
from app.services.post_service import PostService


def getPostService(database: DatabaseSession) -> PostService:
    """Create the post service for one request.

    Args:
        database: The database session.

    Returns:
        The post service.
    """
    return PostService(database)


def getCommentService(database: DatabaseSession) -> CommentService:
    """Create the comment service for one request.

    Args:
        database: The database session.

    Returns:
        The comment service.
    """
    return CommentService(database)


def getImageService() -> ImageService:
    """Create the image service for one request.

    Returns:
        The image service, which stores files in the media folder.
    """
    return ImageService(getSettings().media_root)
