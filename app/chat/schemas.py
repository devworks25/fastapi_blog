"""The JSON formats of the optional FAQ assistant."""

from pydantic import BaseModel, Field

SESSION_PATTERN = r"^[A-Za-z0-9-]{1,64}$"


class ChatRequest(BaseModel):
    """A question, optionally as part of an earlier conversation."""

    question: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, pattern=SESSION_PATTERN)


class RelatedPost(BaseModel):
    """A published post that the answer uses."""

    title: str
    url: str = Field(description="The post's address on the website.")


class ChatResponse(BaseModel):
    """The assistant's answer."""

    session_id: str
    question: str
    answer: str
    related_posts: list[RelatedPost] = Field(description="The published posts that the answer uses")


class ChatEnd(BaseModel):
    """The conversation to delete."""

    session_id: str = Field(pattern=SESSION_PATTERN)
