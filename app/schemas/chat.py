"""The JSON formats of the optional FAQ assistant."""

from pydantic import BaseModel, Field

SESSION_PATTERN = r"^[A-Za-z0-9-]{1,64}$"


class ChatRequest(BaseModel):
    """A question, optionally as part of an earlier conversation."""

    question: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, pattern=SESSION_PATTERN)


class ChatSource(BaseModel):
    """A document or a published post that matched the question."""

    filename: str | None = Field(default=None, description="The document. Empty for a post.")
    page: int | None = None
    title: str | None = Field(default=None, description="The post's title. Empty for a document.")
    url: str | None = Field(default=None, description="The post's address on the website.")


class ChatResponse(BaseModel):
    """The assistant's answer."""

    session_id: str
    question: str
    answer: str
    sources: list[ChatSource] = Field(description="Documents and posts found for this turn")


class ChatEnd(BaseModel):
    """The conversation to delete."""

    session_id: str = Field(pattern=SESSION_PATTERN)
