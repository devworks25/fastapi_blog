"""Endpoints of the chat agent, for signed-in blog users."""

import logging
from collections.abc import Awaitable
from uuid import uuid4

from fastapi import APIRouter, Depends
from fastapi.security import HTTPAuthorizationCredentials

from app.dependencies import DatabaseSession, requireUser, userTokenHeader
from app.exceptions import AppException, ServiceUnavailableError
from app.models import Account
from app.schemas.chat_agent import AgentAnswer, AgentDecisionInput, AgentMessageInput
from app.schemas.common import ErrorResponse
from app.services.chat_agent_service import ChatAgentService

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/chat-agent",
    tags=["Chat agent"],
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)


async def getChatAgentService(
    database: DatabaseSession,
    account: Account = Depends(requireUser),
    authorization: HTTPAuthorizationCredentials = Depends(userTokenHeader),
) -> ChatAgentService:
    """Create the agent service for the caller.

    Args:
        database: The database session.
        account: The caller.
        authorization: The caller's token, which requireUser has checked.

    Returns:
        The service, which acts with the caller's own token.
    """
    chatAgentService = ChatAgentService(account.id, authorization.credentials)
    # An answer can take a while. Saving now frees the database connection for other requests.
    await database.commit()
    return chatAgentService


async def waitForAnswer(answer: Awaitable[AgentAnswer]) -> AgentAnswer:
    """Wait for the agent and explain unexpected failures.

    Args:
        answer: The running work of the agent.

    Returns:
        The agent's answer.

    Raises:
        ServiceUnavailableError: If the AI model, the MCP gateway or Redis is unavailable.
    """
    try:
        return await answer
    except AppException:
        raise
    except Exception as error:
        logger.exception("The chat agent failed")
        raise ServiceUnavailableError("The assistant is unavailable right now. Try again shortly.") from error


@router.post("/messages", response_model=AgentAnswer)
async def sendAgentMessage(
    messageInput: AgentMessageInput, chatAgentService: ChatAgentService = Depends(getChatAgentService)
) -> AgentAnswer:
    """Send a message to the agent. It can answer, or propose a change to approve.

    Args:
        messageInput: The message.
        chatAgentService: Does the work.

    Returns:
        The answer and the session ID for the next message.
    """
    sessionId = messageInput.session_id or str(uuid4())
    return await waitForAnswer(chatAgentService.answerMessage(sessionId, messageInput.text))


@router.post("/decision", response_model=AgentAnswer, responses={409: {"model": ErrorResponse}})
async def decideAgentProposal(
    decisionInput: AgentDecisionInput, chatAgentService: ChatAgentService = Depends(getChatAgentService)
) -> AgentAnswer:
    """Approve or cancel the change that the agent proposed.

    Args:
        decisionInput: The decision.
        chatAgentService: Does the work.

    Returns:
        What happened.
    """
    return await waitForAnswer(
        chatAgentService.decide(
            decisionInput.session_id, decisionInput.proposal_id, decisionInput.is_approved
        )
    )
