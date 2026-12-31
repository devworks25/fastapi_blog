"""JSON endpoints of the optional assistant. Asking needs no sign-in."""

import logging
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, status
from fastapi.concurrency import run_in_threadpool

from app.account.models import Account
from app.auth.dependencies import findUser
from app.core.database import DatabaseSession
from app.core.exceptions import AppException, ServiceUnavailableError
from app.schemas.chat import ChatEnd, ChatRequest, ChatResponse
from app.services.chat_service import ChatService
from app.services.faq_service import NoFaqDataError
from app.services.post_index_service import PostIndexService
from app.services.visitor_limit_service import VisitorLimitService

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["Chat"])


def getChatService(account: Account | None = Depends(findUser)) -> ChatService:
    """Create the chat service for the caller.

    Args:
        account: The caller, or None for a visitor. Conversations are private to each account.

    Returns:
        The chat service with the caller's conversations.
    """
    return ChatService(account.id if account else None)


@router.post("", response_model=ChatResponse)
async def askAssistant(
    chatRequest: ChatRequest,
    request: Request,
    database: DatabaseSession,
    chatService: ChatService = Depends(getChatService),
) -> ChatResponse:
    """Answer a question from the FAQ documents and the published posts.

    Args:
        chatRequest: The question.
        request: Holds the address of a visitor.
        database: The database session.
        chatService: Does the work.

    Returns:
        The answer with its related posts and the session ID for follow-ups.

    Raises:
        NotAuthenticatedError: If the caller sends a token that isn't valid here.
        InvalidInputError: If a visitor's question is too long.
        TooManyRequestsError: If a visitor, or all visitors together, asked too much.
        ServiceUnavailableError: If the documents, OpenAI, Tavily or Redis are unavailable.
    """
    sessionId = chatRequest.session_id or str(uuid4())
    try:
        if chatService.isVisitor:
            address = request.client.host if request.client else "unknown"
            await VisitorLimitService(address).countQuestion(chatRequest.question)
        await PostIndexService(database).updateIndex()
        # An answer can take a while. Saving now frees the database connection for other requests.
        await database.commit()
        # LangChain isn't async, so it runs beside the other requests and doesn't stop them.
        return await run_in_threadpool(chatService.answerQuestion, chatRequest.question, sessionId)
    except NoFaqDataError as error:
        # The message can contain a file name, so it goes only into the log.
        logger.exception("The chat assistant can't read its documents")
        raise ServiceUnavailableError("The chat assistant is unavailable right now.") from error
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
        NotAuthenticatedError: If the caller sends a token that isn't valid here.
        ServiceUnavailableError: If Redis is unavailable.
    """
    try:
        await run_in_threadpool(chatService.endConversation, chatEnd.session_id)
    except Exception as error:
        logger.exception("Could not delete a chat conversation")
        raise ServiceUnavailableError("The conversation couldn't be ended right now.") from error
