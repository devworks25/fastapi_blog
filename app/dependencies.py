"""Checks that FastAPI runs before a protected endpoint."""

from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.auth.okta_logins import OktaLogin, loadAdminLogin, loadUserLogin
from app.core.security import INVALID_TOKEN_MESSAGE, verifyAccessToken
from app.database import provideDatabaseSession
from app.exceptions import NotAuthenticatedError
from app.models import Account
from app.services import account_service

DatabaseSession = Annotated[Session, Depends(provideDatabaseSession)]

# These read the "Authorization: Bearer ..." header of a request.
userTokenHeader = HTTPBearer(scheme_name="Blog user token", auto_error=False)
adminTokenHeader = HTTPBearer(scheme_name="Admin token", auto_error=False)


def findCaller(
    database: Session, oktaLogin: OktaLogin, authorization: HTTPAuthorizationCredentials | None
) -> Account:
    """Check the token of a request and find the caller's account.

    Args:
        database: The database session.
        oktaLogin: The login that protects the endpoint.
        authorization: The Authorization header, or None if it is missing.

    Returns:
        The caller's account.

    Raises:
        NotAuthenticatedError: If the token is missing, invalid or from the other login.
        NotAllowedError: If the admin group is missing.
        ServiceUnavailableError: If this login isn't configured or Okta is unreachable.
    """
    if authorization is None:
        raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)
    verifiedPerson = verifyAccessToken(oktaLogin, authorization.credentials)
    return account_service.findOrCreateAccount(database, verifiedPerson)


def requireUser(
    database: DatabaseSession,
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(userTokenHeader)],
) -> Account:
    """Allow only blog users.

    Args:
        database: The database session.
        authorization: The Authorization header.

    Returns:
        The blog user's account.

    Raises:
        NotAuthenticatedError: If there is no valid blog user token.
        ServiceUnavailableError: If the user login isn't configured or Okta is unreachable.
    """
    return findCaller(database, loadUserLogin(), authorization)


def requireAdmin(
    database: DatabaseSession,
    authorization: Annotated[HTTPAuthorizationCredentials | None, Depends(adminTokenHeader)],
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
    return findCaller(database, loadAdminLogin(), authorization)


# An endpoint with a parameter of one of these types is protected.
SignedInUser = Annotated[Account, Depends(requireUser)]
SignedInAdmin = Annotated[Account, Depends(requireAdmin)]
