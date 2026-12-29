"""The JSON formats for posts, tags and cover images."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.schemas.common import DatabaseResponse

TagName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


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


class ImageResponse(BaseModel):
    """A stored cover image."""

    path: str
