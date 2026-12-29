"""FastAPI dependencies that decide who may call what."""

import logging
import secrets
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Form, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from ..core.errors import NotAllowedError, NotAuthenticatedError, ServiceUnavailableError
from ..db.database import provideSession
from ..db.models import Account
from ..services import accountService
from .realms import OktaRealm, loadAdminRealm, loadUserRealm
from .sessions import LoginSession, sessionStore
from .tokens import INVALID_TOKEN_MESSAGE, tokenVerifier

logger = logging.getLogger(__name__)
DatabaseSession = Annotated[Session, Depends(provideSession)]
userBearer = HTTPBearer(scheme_name="Blog user token", auto_error=False)
adminBearer = HTTPBearer(scheme_name="Admin token", auto_error=False)


class LoginRequiredError(Exception):
    """A page needs a session. The error handler redirects to the right login."""

    realm: OktaRealm


@dataclass(frozen=True)
class SignedInPerson:
    """The account and session behind a page request."""

    account: Account
    session: LoginSession


def authenticateBearer(
    realm: OktaRealm, credentials: HTTPAuthorizationCredentials | None, database: Session
) -> Account:
    """Verify an API request's bearer token for one login.

    Args:
        realm: The login that protects the endpoint.
        credentials: The Authorization header, if there is one.
        database: The database session.

    Returns:
        The caller's account.

    Raises:
        NotAuthenticatedError: If the token is missing, invalid or from the other login.
        NotAllowedError: If the admin group is missing.
        ServiceUnavailableError: If this login isn't configured or Okta is unreachable.
    """
    if credentials is None:
        raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)
    return accountService.recordAccount(database, tokenVerifier.verifyAccessToken(realm, credentials.credentials))


def requireApiUser(
    database: DatabaseSession, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(userBearer)]
) -> Account:
    """Allow only blog user tokens.

    Args:
        database: The database session.
        credentials: The Authorization header.

    Returns:
        The blog user's account.

    Raises:
        NotAuthenticatedError: If there is no valid blog user token.
        ServiceUnavailableError: If the user login isn't configured or Okta is unreachable.
    """
    return authenticateBearer(loadUserRealm(), credentials, database)


def requireApiAdmin(
    database: DatabaseSession, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(adminBearer)]
) -> Account:
    """Allow only admin tokens that carry the admin group.

    Args:
        database: The database session.
        credentials: The Authorization header.

    Returns:
        The administrator's account.

    Raises:
        NotAuthenticatedError: If there is no valid admin token.
        NotAllowedError: If the admin group is missing.
        ServiceUnavailableError: If the admin login isn't configured or Okta is unreachable.
    """
    return authenticateBearer(loadAdminRealm(), credentials, database)


def findPerson(realm: OktaRealm, request: Request, database: Session) -> SignedInPerson | None:
    """Find the signed-in person behind a page request and re-check their token.

    Args:
        realm: The login the page belongs to.
        request: The page request.
        database: The database session.

    Returns:
        The person, or None when nobody is signed in to this login.

    Raises:
        NotAllowedError: If the admin group is missing.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    sessionId = request.cookies.get(realm.sessionCookie)
    session = sessionStore.fetchSession(realm.role, sessionId) if sessionId else None
    if session is None:
        return None
    try:
        identity = tokenVerifier.verifyAccessToken(realm, session.accessToken)
    except NotAuthenticatedError:
        return None
    return SignedInPerson(accountService.recordAccount(database, identity), session)


def findPageUser(request: Request, database: DatabaseSession) -> SignedInPerson | None:
    """Find the signed-in blog user on a page that anyone may open.

    Args:
        request: The page request.
        database: The database session.

    Returns:
        The person, or None for an anonymous reader. Readers also count as
        anonymous while Redis or Okta is unreachable, so that posts stay readable.
    """
    try:
        return findPerson(loadUserRealm(), request, database)
    except ServiceUnavailableError:
        logger.warning("Showing a page without the reader's session, because a login service is unavailable")
        return None


def requirePerson(realm: OktaRealm, person: SignedInPerson | None) -> SignedInPerson:
    """Insist that someone is signed in.

    Args:
        realm: The login the page belongs to.
        person: The person found, if any.

    Returns:
        The same person.

    Raises:
        LoginRequiredError: If nobody is signed in.
    """
    if person is None:
        error = LoginRequiredError()
        error.realm = realm
        raise error
    return person


def requirePageUser(person: Annotated[SignedInPerson | None, Depends(findPageUser)]) -> SignedInPerson:
    """Allow only signed-in blog users to open a page.

    Args:
        person: The person found, if any.

    Returns:
        The signed-in blog user.

    Raises:
        LoginRequiredError: If nobody is signed in as a blog user.
    """
    return requirePerson(loadUserRealm(), person)


def requirePageAdmin(request: Request, database: DatabaseSession) -> SignedInPerson:
    """Allow only signed-in administrators to open a page.

    Args:
        request: The page request.
        database: The database session.

    Returns:
        The signed-in administrator.

    Raises:
        LoginRequiredError: If nobody is signed in as an administrator.
        NotAllowedError: If the admin group is missing.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    realm = loadAdminRealm()
    return requirePerson(realm, findPerson(realm, request, database))


def checkFormToken(person: SignedInPerson, formToken: str) -> None:
    """Reject forms that weren't sent from the blog's own pages.

    Args:
        person: The signed-in person.
        formToken: The hidden value sent with the form.

    Raises:
        NotAllowedError: If the value doesn't match the session.
    """
    if not secrets.compare_digest(formToken.encode(), person.session.csrfToken.encode()):
        raise NotAllowedError("This form has expired. Reload the page and try again.")


def requireUserForm(
    person: Annotated[SignedInPerson, Depends(requirePageUser)], formToken: Annotated[str, Form()] = ""
) -> SignedInPerson:
    """Allow a form post only from a signed-in blog user's own page.

    Args:
        person: The signed-in blog user.
        formToken: The hidden form value.

    Returns:
        The signed-in blog user.

    Raises:
        NotAllowedError: If the form token is wrong.
    """
    checkFormToken(person, formToken)
    return person


def requireAdminForm(
    person: Annotated[SignedInPerson, Depends(requirePageAdmin)], formToken: Annotated[str, Form()] = ""
) -> SignedInPerson:
    """Allow a form post only from a signed-in administrator's own page.

    Args:
        person: The signed-in administrator.
        formToken: The hidden form value.

    Returns:
        The signed-in administrator.

    Raises:
        NotAllowedError: If the form token is wrong.
    """
    checkFormToken(person, formToken)
    return person


ApiUser = Annotated[Account, Depends(requireApiUser)]
ApiAdmin = Annotated[Account, Depends(requireApiAdmin)]
PageVisitor = Annotated[SignedInPerson | None, Depends(findPageUser)]
PageUser = Annotated[SignedInPerson, Depends(requirePageUser)]
PageAdmin = Annotated[SignedInPerson, Depends(requirePageAdmin)]
UserForm = Annotated[SignedInPerson, Depends(requireUserForm)]
AdminForm = Annotated[SignedInPerson, Depends(requireAdminForm)]
