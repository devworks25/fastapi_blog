"""JSON endpoints of the optional FAQ assistant, for signed-in blog users."""

import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, status
from fastapi.concurrency import run_in_threadpool

from app.dependencies import DatabaseSession, requireUser
from app.exceptions import AppException, ServiceUnavailableError
from app.models import Account
from app.schemas.chat import ChatEnd, ChatRequest, ChatResponse
from app.services.chat_service import ChatService
from app.services.faq_service import NoFaqDataError
from app.services.post_index_service import PostIndexService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["Chat"])


def getChatService(account: Account = Depends(requireUser)) -> ChatService:
    """Create the chat service for the caller.

    Args:
        account: The caller. Conversations are private to each account.

    Returns:
        The chat service with the caller's conversations.
    """
    return ChatService(account.id)


@router.post("", response_model=ChatResponse)
async def askAssistant(
    chatRequest: ChatRequest, database: DatabaseSession, chatService: ChatService = Depends(getChatService)
) -> ChatResponse:
    """Answer a question from the FAQ documents and the published posts.

    Args:
        chatRequest: The question.
        database: The database session.
        chatService: Does the work.

    Returns:
        The answer with its sources and the session ID for follow-ups.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
        ServiceUnavailableError: If the documents, OpenAI, Tavily or Redis are unavailable.
    """
    sessionId = chatRequest.session_id or str(uuid4())
    try:
        await PostIndexService(database).updateIndex()
        # An answer can take a while. Saving now frees the database connection for other requests.
        await database.commit()
        # LangChain isn't async, so it runs beside the other requests and doesn't stop them.
        return await run_in_threadpool(chatService.answerQuestion, chatRequest.question, sessionId)
    except NoFaqDataError as error:
        raise ServiceUnavailableError(str(error)) from error
    except AppException:
        raise
    except Exception as error:
        logger.exception("Chat request failed")
        raise ServiceUnavailableError("The chat assistant is unavailable right now.") from error


@router.post("/end", status_code=status.HTTP_204_NO_CONTENT)
async def finishConversation(chatEnd: ChatEnd, chatService: ChatService = Depends(getChatService)) -> None:
    """Delete one of the caller's conversations.

    Args:
        chatEnd: The conversation's session ID.
        chatService: Does the work.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
        ServiceUnavailableError: If Redis is unavailable.
    """
    try:
        await run_in_threadpool(chatService.endConversation, chatEnd.session_id)
    except Exception as error:
        logger.exception("Could not delete a chat conversation")
        raise ServiceUnavailableError("The conversation couldn't be ended right now.") from error
