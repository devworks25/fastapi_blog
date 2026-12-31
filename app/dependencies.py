"""What FastAPI prepares before an endpoint runs: the session, the caller and the services."""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.okta_logins import OktaLogin, loadAdminLogin, loadAgentLogin, loadUserLogin
from app.auth.sign_in import SignInService
from app.config import getSettings
from app.core.security import INVALID_TOKEN_MESSAGE, verifyAccessToken
from app.database import getDatabaseSession
from app.exceptions import NotAuthenticatedError
from app.models import Account
from app.services.account_service import AccountService
from app.services.comment_service import CommentService
from app.services.image_service import ImageService
from app.services.post_service import PostService

# scope="function" saves the changes before the answer is sent. A caller therefore
# never gets a success message for something that couldn't be saved.
DatabaseSession = Annotated[AsyncSession, Depends(getDatabaseSession, scope="function")]

# These read the "Authorization: Bearer ..." header of a request.
userTokenHeader = HTTPBearer(scheme_name="Blog user token", auto_error=False)
adminTokenHeader = HTTPBearer(scheme_name="Admin token", auto_error=False)


async def findCaller(
    database: AsyncSession, oktaLogin: OktaLogin, authorization: HTTPAuthorizationCredentials | None
) -> Account:
    """Check the token of a request and find the caller's account.

    Args:
        database: The database session.
        oktaLogin: The login that protects the endpoint.
        authorization: The Authorization header, or None if it is missing.

    Returns:
        The caller's account.

    Raises:
        NotAuthenticatedError: If the token is missing, invalid or from another login.
        NotAllowedError: If the required group is missing.
        ServiceUnavailableError: If this login isn't configured or Okta is unreachable.
    """
    if authorization is None:
        raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)
    verifiedPerson = await verifyAccessToken(oktaLogin, authorization.credentials)
    return await AccountService(database).findOrCreateAccount(verifiedPerson)


async def requireUser(
    database: DatabaseSession,
    authorization: HTTPAuthorizationCredentials | None = Depends(userTokenHeader),
) -> Account:
    """Allow blog users, and agents, who may do the same as blog users.

    Args:
        database: The database session.
        authorization: The Authorization header.

    Returns:
        The account of the blog user or agent.

    Raises:
        NotAuthenticatedError: If there is no valid token of a blog user or agent.
        NotAllowedError: If an agent's token lacks the agent group.
        ServiceUnavailableError: If the login isn't configured or Okta is unreachable.
    """
    try:
        return await findCaller(database, loadUserLogin(), authorization)
    except NotAuthenticatedError:
        return await findCaller(database, loadAgentLogin(), authorization)


async def findUser(
    database: DatabaseSession,
    authorization: HTTPAuthorizationCredentials | None = Depends(userTokenHeader),
) -> Account | None:
    """Allow everyone, and find out who it is if they are signed in.

    Args:
        database: The database session.
        authorization: The Authorization header.

    Returns:
        The account of the blog user or agent, or None for a visitor without a token.

    Raises:
        NotAuthenticatedError: If there is a token, but it isn't valid here.
        NotAllowedError: If an agent's token lacks the agent group.
        ServiceUnavailableError: If the login isn't configured or Okta is unreachable.
    """
    if authorization is None:
        return None
    return await requireUser(database, authorization)


async def requireAdmin(
    database: DatabaseSession,
    authorization: HTTPAuthorizationCredentials | None = Depends(adminTokenHeader),
) -> Account:
    """Allow only administrators.

    Args:
        database: The database session.
        authorization: The Authorization header.

    Returns:
        The administrator's account.

    Raises:
        NotAuthenticatedError: If there is no valid admin token.
        NotAllowedError: If the admin group is missing.
        ServiceUnavailableError: If the admin login isn't configured or Okta is unreachable.
    """
    return await findCaller(database, loadAdminLogin(), authorization)


async def requireAccount(
    database: DatabaseSession,
    authorization: HTTPAuthorizationCredentials | None = Depends(userTokenHeader),
) -> Account:
    """Allow everyone who is signed in, with any login.

    Args:
        database: The database session.
        authorization: The Authorization header.

    Returns:
        The caller's account.

    Raises:
        NotAuthenticatedError: If there is no valid token.
        NotAllowedError: If a token of an administrator or agent lacks the group.
        ServiceUnavailableError: If the login isn't configured or Okta is unreachable.
    """
    try:
        return await requireUser(database, authorization)
    except NotAuthenticatedError:
        return await findCaller(database, loadAdminLogin(), authorization)


def getPostService(database: DatabaseSession) -> PostService:
    """Create the post service for one request.

    Args:
        database: The database session.

    Returns:
        The post service.
    """
    return PostService(database)


def getCommentService(database: DatabaseSession) -> CommentService:
    """Create the comment service for one request.

    Args:
        database: The database session.

    Returns:
        The comment service.
    """
    return CommentService(database)


def getImageService() -> ImageService:
    """Create the image service for one request.

    Returns:
        The image service, which stores files in the media folder.
    """
    return ImageService(getSettings().media_root)


def getUserSignInService(database: DatabaseSession) -> SignInService:
    """Create the service for the blog user sign-in.

    Args:
        database: The database session.

    Returns:
        The sign-in service with the blog user login.
    """
    return SignInService(loadUserLogin(), database)


def getAgentSignInService(database: DatabaseSession) -> SignInService:
    """Create the service for the agent sign-in.

    Args:
        database: The database session.

    Returns:
        The sign-in service with the agent login.
    """
    return SignInService(loadAgentLogin(), database)


def getAdminSignInService(database: DatabaseSession) -> SignInService:
    """Create the service for the administrator sign-in.

    Args:
        database: The database session.

    Returns:
        The sign-in service with the administrator login.
    """
    return SignInService(loadAdminLogin(), database)
