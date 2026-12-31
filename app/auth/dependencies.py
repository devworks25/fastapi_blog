"""Finds the caller of a request and checks what they may do."""

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.account.models import Account
from app.account.service import AccountService
from app.auth.okta_logins import OktaLogin, loadAdminLogin, loadAgentLogin, loadUserLogin
from app.auth.service import SignInService
from app.auth.token_check import INVALID_TOKEN_MESSAGE, verifyAccessToken
from app.core.database import DatabaseSession
from app.core.exceptions import NotAuthenticatedError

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
