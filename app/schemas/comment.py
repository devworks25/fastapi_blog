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
    # "admin" marks answers by an administrator.
    role: str


class CommentResponse(DatabaseResponse):
    """A comment as readers and its writer see it."""

    id: int
    body: str
    created_at: datetime
    account: CommentAuthorResponse
    # True while the comment waits for approval.
    is_hidden: bool


class AdminCommentResponse(CommentResponse):
    """A comment as administrators see it."""

    post_id: int


class CommentListResponse(BaseModel):
    """One page of comments for moderation."""

    data: list[AdminCommentResponse]
    total: int
    page: int
    page_size: int
