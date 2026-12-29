"""Validated input and shared result types for the blog rules."""

from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

COMMENT_MAX_LENGTH = 2000
TagName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class PostInput(BaseModel):
    """What an administrator can set on a post."""

    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1, max_length=200_000)
    summary: str = Field(default="", max_length=400)
    slug: str = Field(default="", max_length=180, description="Left empty, it is made from the title.")
    author_name: str | None = Field(default=None, max_length=200, description="Left empty, it is your own name.")
    cover_image: str | None = Field(default=None, max_length=1000, description="A /media/ path or an https:// address.")
    tags: list[TagName] = Field(default_factory=list, max_length=10)

    @field_validator("cover_image")
    @classmethod
    def checkCoverImage(cls, value: str | None) -> str | None:
        """Accept only uploaded images and https addresses.

        Args:
            value: The entered address.

        Returns:
            The address, or None when it is empty.

        Raises:
            ValueError: If the address has another form.
        """
        if not value:
            return None
        if not value.startswith(("/media/", "https://")):
            raise ValueError("Use an uploaded image or an https:// address")
        return value


class CommentInput(BaseModel):
    """What a signed-in user can write."""

    model_config = ConfigDict(str_strip_whitespace=True)

    body: str = Field(min_length=1, max_length=COMMENT_MAX_LENGTH)


@dataclass(frozen=True)
class PageOf[Item]:
    """One page of a longer list."""

    items: list[Item]
    total: int
    page: int
    pageSize: int

    @property
    def pageCount(self) -> int:
        """Count the pages in the whole list.

        Returns:
            The number of pages, at least one.
        """
        return max(1, -(-self.total // self.pageSize))
