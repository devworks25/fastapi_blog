from typing import Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    session: Literal["active", "end"] = "active"
    session_id: str | None = Field(default=None, min_length=1, max_length=128)


class FAQSource(BaseModel):
    filename: str
    page: int | None = None


class ChatResponse(BaseModel):
    session_id: str
    question: str
    answer: str
    session_ended: bool = False
    sources: list[FAQSource] = Field(default_factory=list, description="FAQ documents retrieved for this turn")
