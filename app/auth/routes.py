"""Sign-in, callback and sign-out routes for both logins."""

import logging
import secrets
import time
from typing import Annotated

from fastapi import APIRouter, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..core.config import loadSettings
from ..core.errors import LoginFailedError, NotAuthenticatedError, ServiceUnavailableError
from ..services import accountService
from .dependencies import AdminForm, DatabaseSession, SignedInPerson, UserForm
from .oktaClient import oktaClient
from .realms import OktaRealm, loadAdminRealm, loadUserRealm
from .sessions import LOGIN_ATTEMPT_SECONDS, LoginAttempt, sessionStore
from .tokens import tokenVerifier

logger = logging.getLogger(__name__)
router = APIRouter(include_in_schema=False)
RESTART_MESSAGE = "This sign-in link is no longer valid. Start again."


def chooseReturnPath(path: str, fallback: str) -> str:
    """Accept only addresses inside this blog as the place to return to.

    Args:
        path: The requested address.
        fallback: The address to use when the requested one is not safe.

    Returns:
        A path that starts with a single slash.
    """
    hasUnsafeCharacter = "\\" in path or any(ord(character) < 32 for character in path)
    if not path.startswith("/") or path.startswith("//") or hasUnsafeCharacter:
        return fallback
    return path


def buildAttemptCookie(realm: OktaRealm) -> dict[str, str]:
    """Name the short-lived cookie that ties a sign-in to one browser.

    Args:
        realm: The login being used.

    Returns:
        The cookie's name and path.
    """
    return {"key": f"blog_{realm.role.value}_login", "path": f"/auth/{realm.role.value}"}


def startLogin(realm: OktaRealm, returnPath: str) -> RedirectResponse:
    """Send the browser to Okta and remember the attempt.

    Args:
        realm: The login to use.
        returnPath: Where to go after signing in.

    Returns:
        The redirect to Okta.

    Raises:
        ServiceUnavailableError: If this login isn't configured or Redis is unreachable.
    """
    if not realm.isConfigured():
        raise ServiceUnavailableError("Sign-in isn't configured yet. Follow doc/setup-guide.md to connect Okta.")
    attempt = LoginAttempt(role=realm.role, returnPath=returnPath)
    sessionStore.saveLoginAttempt(attempt)
    response = RedirectResponse(oktaClient.buildAuthorizationUrl(realm, attempt), status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        **buildAttemptCookie(realm),
        value=attempt.state,
        max_age=LOGIN_ATTEMPT_SECONDS,
        httponly=True,
        secure=loadSettings().usesSecureCookies(),
        samesite="lax",
    )
    return response


def finishLogin(
    realm: OktaRealm, request: Request, database: Session, code: str, state: str, error: str
) -> RedirectResponse:
    """Verify Okta's answer and open a session for this login only.

    Args:
        realm: The login whose callback was called.
        request: The callback request.
        database: The database session.
        code: Okta's one-time code.
        state: The state value from the callback.
        error: Okta's error code, if the sign-in was refused.

    Returns:
        A redirect to the page the person came from, with the session cookie.

    Raises:
        LoginFailedError: If the attempt is unknown, reused, from another
            browser, refused by Okta, or returns an invalid token.
        NotAllowedError: If an administrator lacks the required group.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    attemptCookie = buildAttemptCookie(realm)
    cookieState = request.cookies.get(attemptCookie["key"], "")
    if not state or not secrets.compare_digest(cookieState.encode(), state.encode()):
        raise LoginFailedError(RESTART_MESSAGE)
    attempt = sessionStore.consumeLoginAttempt(realm.role, state)
    if attempt is None:
        raise LoginFailedError(RESTART_MESSAGE)
    if error or not code:
        logger.warning("Okta refused a %s sign-in: %r", realm.role.value, error[:80])
        raise LoginFailedError("Okta didn't complete the sign-in. Check that your account has access, then try again.")

    tokens = oktaClient.exchangeCode(realm, code, attempt.codeVerifier)
    try:
        claims = tokenVerifier.verifyIdToken(realm, tokens.idToken, attempt.nonce)
        identity = tokenVerifier.verifyAccessToken(realm, tokens.accessToken)
    except NotAuthenticatedError as failure:
        logger.warning("A %s sign-in returned an invalid token", realm.role.value)
        raise LoginFailedError("The sign-in couldn't be verified. Start again.") from failure
    if claims["sub"] != identity.oktaUserId:
        raise LoginFailedError("The sign-in couldn't be verified. Start again.")

    profile = oktaClient.fetchProfile(realm, tokens.accessToken, identity.oktaUserId)
    accountService.recordAccount(database, identity, **profile)
    lifetime = identity.expiresAt - int(time.time())
    session = sessionStore.createSession(realm.role, tokens, lifetime)
    response = RedirectResponse(attempt.returnPath, status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        realm.sessionCookie,
        session.sessionId,
        max_age=max(lifetime, 1),
        path=realm.sessionCookiePath,
        httponly=True,
        secure=loadSettings().usesSecureCookies(),
        samesite="lax",
    )
    response.delete_cookie(**attemptCookie)
    return response


def endLogin(realm: OktaRealm, person: SignedInPerson) -> RedirectResponse:
    """End the blog session and the Okta session.

    Args:
        realm: The login to sign out of.
        person: The signed-in person.

    Returns:
        The redirect to Okta's sign-out address.

    Raises:
        ServiceUnavailableError: If Redis is unreachable.
    """
    sessionStore.deleteSession(realm.role, person.session.sessionId)
    returnUrl = f"{loadSettings().base_url}/"
    logoutUrl = oktaClient.buildLogoutUrl(realm, person.session.idToken, returnUrl)
    response = RedirectResponse(logoutUrl, status.HTTP_303_SEE_OTHER)
    response.delete_cookie(realm.sessionCookie, path=realm.sessionCookiePath)
    return response


@router.get("/login")
def startUserLogin(next: Annotated[str, Query(max_length=500)] = "/") -> RedirectResponse:
    """Start the blog user sign-in.

    Args:
        next: The page to return to afterwards.

    Returns:
        The redirect to the Blog Users authorization server.

    Raises:
        ServiceUnavailableError: If the login isn't configured or Redis is unreachable.
    """
    return startLogin(loadUserRealm(), chooseReturnPath(next, "/"))


@router.get("/admin/login")
def startAdminLogin(next: Annotated[str, Query(max_length=500)] = "/admin") -> RedirectResponse:
    """Start the administrator sign-in.

    Args:
        next: The admin page to return to afterwards.

    Returns:
        The redirect to the Blog Admins authorization server.

    Raises:
        ServiceUnavailableError: If the login isn't configured or Redis is unreachable.
    """
    return startLogin(loadAdminRealm(), chooseReturnPath(next, "/admin"))


@router.get("/auth/user/callback")
def finishUserLogin(
    request: Request, database: DatabaseSession, code: str = "", state: str = "", error: str = ""
) -> RedirectResponse:
    """Finish the blog user sign-in.

    Args:
        request: The callback request.
        database: The database session.
        code: Okta's one-time code.
        state: The state value from the callback.
        error: Okta's error code, if any.

    Returns:
        A redirect with the blog user session cookie.

    Raises:
        LoginFailedError: If the sign-in can't be verified.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    return finishLogin(loadUserRealm(), request, database, code, state, error)


@router.get("/auth/admin/callback")
def finishAdminLogin(
    request: Request, database: DatabaseSession, code: str = "", state: str = "", error: str = ""
) -> RedirectResponse:
    """Finish the administrator sign-in.

    Args:
        request: The callback request.
        database: The database session.
        code: Okta's one-time code.
        state: The state value from the callback.
        error: Okta's error code, if any.

    Returns:
        A redirect with the admin session cookie.

    Raises:
        LoginFailedError: If the sign-in can't be verified.
        NotAllowedError: If the admin group is missing.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    return finishLogin(loadAdminRealm(), request, database, code, state, error)


@router.post("/logout")
def endUserLogin(person: UserForm) -> RedirectResponse:
    """Sign a blog user out.

    Args:
        person: The signed-in blog user.

    Returns:
        The redirect to Okta's sign-out address.

    Raises:
        ServiceUnavailableError: If Redis is unreachable.
    """
    return endLogin(loadUserRealm(), person)


@router.post("/admin/logout")
def endAdminLogin(person: AdminForm) -> RedirectResponse:
    """Sign an administrator out.

    Args:
        person: The signed-in administrator.

    Returns:
        The redirect to Okta's sign-out address.

    Raises:
        ServiceUnavailableError: If Redis is unreachable.
    """
    return endLogin(loadAdminRealm(), person)
