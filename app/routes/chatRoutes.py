"""JSON endpoints of the optional FAQ assistant, for signed-in blog users."""

import logging
from uuid import uuid4

from fastapi import APIRouter, status
from pydantic import BaseModel, Field

from app.auth.access import SignedInUser
from app.chat.assistant import answerQuestion, endConversation
from app.chat.faqDocuments import NoFaqDataError
from app.errors import BlogError, ServiceUnavailableError

SESSION_PATTERN = r"^[A-Za-z0-9-]{1,64}$"
logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/chat", tags=["Chat"])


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


@router.post("")
def askAssistant(account: SignedInUser, chatRequest: ChatRequest) -> ChatResponse:
    """Answer a question from the FAQ documents.

    Args:
        account: The caller. Conversations are private to each account.
        chatRequest: The question.

    Returns:
        The answer with its sources and the session ID for follow-ups.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
        ServiceUnavailableError: If the documents, OpenAI, Tavily or Redis are unavailable.
    """
    sessionId = chatRequest.session_id or str(uuid4())
    try:
        result = answerQuestion(chatRequest.question, f"{account.id}:{sessionId}")
    except NoFaqDataError as error:
        raise ServiceUnavailableError(str(error)) from error
    except BlogError:
        raise
    except Exception as error:
        logger.exception("Chat request failed")
        raise ServiceUnavailableError("The chat assistant is unavailable right now.") from error
    return ChatResponse(session_id=sessionId, question=chatRequest.question, **result)


@router.post("/end", status_code=status.HTTP_204_NO_CONTENT)
def finishConversation(account: SignedInUser, chatEnd: ChatEnd) -> None:
    """Delete one of the caller's conversations.

    Args:
        account: The caller.
        chatEnd: The conversation's session ID.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
        ServiceUnavailableError: If Redis is unavailable.
    """
    try:
        endConversation(f"{account.id}:{chatEnd.session_id}")
    except Exception as error:
        logger.exception("Could not delete a chat conversation")
        raise ServiceUnavailableError("The conversation couldn't be ended right now.") from error
