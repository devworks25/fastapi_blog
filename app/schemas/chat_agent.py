"""The JSON formats of the chat agent."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.chat import SESSION_PATTERN


class AgentMessageInput(BaseModel):
    """What the person wrote, optionally as part of an earlier conversation."""

    text: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    session_id: str | None = Field(default=None, pattern=SESSION_PATTERN)


class AgentDecisionInput(BaseModel):
    """The person's answer to a proposal."""

    session_id: str = Field(pattern=SESSION_PATTERN)
    proposal_id: str = Field(max_length=200)
    is_approved: bool


class AgentProposal(BaseModel):
    """A change that happens only after the person approves it. It shows everything that is sent."""

    id: str
    action: Literal["create_post", "add_comment", "delete_post"]
    post_title: str
    text: str = Field(default="", description="The new post in Markdown, or the comment")
    summary: str = ""
    tags: list[str] = []


class AgentOutcome(BaseModel):
    """What really happened after an approval, from the program and not from the AI."""

    is_successful: bool
    message: str


class AgentAnswer(BaseModel):
    """The agent's answer to a message or a decision."""

    session_id: str
    reply: str = Field(default="", description="The AI's text in Markdown. Can be empty.")
    proposal: AgentProposal | None = None
    outcome: AgentOutcome | None = None
