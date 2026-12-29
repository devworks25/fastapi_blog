"""The JSON formats for comments."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import DatabaseResponse

COMMENT_MAX_LENGTH = 2000


class CommentInput(BaseModel):
    """What a signed-in user can write."""

    model_config = ConfigDict(str_strip_whitespace=True)

    body: str = Field(min_length=1, max_length=COMMENT_MAX_LENGTH)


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
