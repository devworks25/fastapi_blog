"""The JSON formats of the optional FAQ assistant."""

from pydantic import BaseModel, Field

SESSION_PATTERN = r"^[A-Za-z0-9-]{1,64}$"


class ChatRequest(BaseModel):
    """A question, optionally as part of an earlier conversation."""

    question: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, pattern=SESSION_PATTERN)


class FaqSource(BaseModel):
    """A document that matched the question."""

    filename: str
    page: int | None = None


class ChatResponse(BaseModel):
    """The assistant's answer."""

    session_id: str
    question: str
    answer: str
    sources: list[FaqSource] = Field(description="FAQ documents found for this turn")


class ChatEnd(BaseModel):
    """The conversation to delete."""

    session_id: str = Field(pattern=SESSION_PATTERN)
