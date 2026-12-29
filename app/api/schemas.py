"""JSON shapes returned by the API."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict

from ..services.schemas import PostInput


class ApiModel(BaseModel):
    """Base for responses that are read from database objects."""

    model_config = ConfigDict(from_attributes=True)


class TagData(ApiModel):
    """A tag."""

    name: str
    slug: str


class TagCount(TagData):
    """A tag with its number of published posts."""

    post_count: int


class PostSummary(ApiModel):
    """A post in a list."""

    id: int
    title: str
    slug: str
    summary: str
    cover_image: str | None
    status: str
    author_name: str | None
    tags: list[TagData]
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PostData(PostSummary):
    """A complete post."""

    content: str


class PostCreate(PostInput):
    """A new post."""

    publish: bool = False


class PostPage(BaseModel):
    """One page of posts."""

    data: list[PostSummary]
    total: int
    page: int
    page_size: int


class CommentAuthor(ApiModel):
    """The public part of an account."""

    id: int
    display_name: str


class CommentData(ApiModel):
    """A comment that readers can see."""

    id: int
    body: str
    created_at: datetime
    account: CommentAuthor


class ModeratedComment(CommentData):
    """A comment as administrators see it."""

    post_id: int
    is_hidden: bool


class CommentPage(BaseModel):
    """One page of comments for moderation."""

    data: list[ModeratedComment]
    total: int
    page: int
    page_size: int


class ProfileData(ApiModel):
    """The caller's own account."""

    id: int
    role: str
    email: str
    display_name: str
    created_at: datetime


class ImageData(BaseModel):
    """A stored cover image."""

    path: str


class ErrorData(BaseModel):
    """The body of every expected error."""

    detail: str
