"""JSON endpoints of the optional FAQ assistant, for signed-in blog users."""

import logging
from uuid import uuid4

from fastapi import APIRouter, status

from app.dependencies import SignedInUser
from app.exceptions import BlogError, ServiceUnavailableError
from app.schemas.chat import ChatEnd, ChatRequest, ChatResponse
from app.services.chat_service import answerQuestion, endConversation
from app.services.faq_service import NoFaqDataError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["Chat"])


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
