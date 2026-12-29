"""The JSON that the API accepts and returns. Pydantic checks every value."""

from datetime import datetime
from typing import Annotated

from fastapi import Path, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

COMMENT_MAX_LENGTH = 2000
# The largest number that fits into a PostgreSQL integer column.
LARGEST_DATABASE_ID = 2**31 - 1
TagName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]

# Values in the address of a request.
DatabaseId = Annotated[int, Path(ge=1, le=LARGEST_DATABASE_ID)]
PageNumber = Annotated[int, Query(ge=1, le=100_000)]
PageSize = Annotated[int, Query(ge=1, le=100)]
TagSlug = Annotated[str, Query(max_length=180)]
SearchText = Annotated[str, Query(max_length=100)]


class PostInput(BaseModel):
    """What an administrator can set on a post."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=200_000)
    summary: str = Field(default="", max_length=400)
    slug: str = Field(default="", max_length=180, description="Left empty, it is made from the title.")
    author_name: str | None = Field(
        default=None, max_length=200, description="Left empty, it is your own name."
    )
    cover_image: str | None = Field(
        default=None, max_length=1000, description="A /media/ path or an https:// address."
    )
    tags: list[TagName] = Field(default_factory=list, max_length=10)

    @field_validator("cover_image")
    @classmethod
    def checkCoverImage(cls, address: str | None) -> str | None:
        """Accept only uploaded images and https addresses.

        Args:
            address: The entered address.

        Returns:
            The address, or None when it is empty.

        Raises:
            ValueError: If the address has another form.
        """
        if not address:
            return None
        if not address.startswith(("/media/", "https://")):
            raise ValueError("Use an uploaded image or an https:// address")
        return address


class NewPostInput(PostInput):
    """What an administrator sends to create a post."""

    publish: bool = False


class CommentInput(BaseModel):
    """What a signed-in user can write."""

    model_config = ConfigDict(str_strip_whitespace=True)

    body: str = Field(min_length=1, max_length=COMMENT_MAX_LENGTH)


class DatabaseResponse(BaseModel):
    """Base for answers that FastAPI fills from a database object."""

    model_config = ConfigDict(from_attributes=True)


class TagResponse(DatabaseResponse):
    """A tag."""

    name: str
    slug: str


class TagWithCountResponse(TagResponse):
    """A tag with its number of published posts."""

    post_count: int


class PostSummaryResponse(DatabaseResponse):
    """A post in a list."""

    id: int
    title: str
    slug: str
    summary: str
    cover_image: str | None
    status: str
    author_name: str | None
    tags: list[TagResponse]
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class PostResponse(PostSummaryResponse):
    """A complete post."""

    content: str


class PostListResponse(BaseModel):
    """One page of posts."""

    data: list[PostSummaryResponse]
    total: int
    page: int
    page_size: int


class CommentAuthorResponse(DatabaseResponse):
    """The public part of an account."""

    id: int
    display_name: str


class CommentResponse(DatabaseResponse):
    """A comment that readers can see."""

    id: int
    body: str
    created_at: datetime
    account: CommentAuthorResponse


class AdminCommentResponse(CommentResponse):
    """A comment as administrators see it."""

    post_id: int
    is_hidden: bool


class CommentListResponse(BaseModel):
    """One page of comments for moderation."""

    data: list[AdminCommentResponse]
    total: int
    page: int
    page_size: int


class ProfileResponse(DatabaseResponse):
    """The caller's own account."""

    id: int
    role: str
    email: str
    display_name: str
    created_at: datetime


class ImageResponse(BaseModel):
    """A stored cover image."""

    path: str


class ErrorResponse(BaseModel):
    """The body of every expected error."""

    detail: str


class SignInResponse(BaseModel):
    """The answer to a finished sign-in. Send the token in the Authorization header."""

    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    role: str
    display_name: str
