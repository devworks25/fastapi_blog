"""The steps of an Okta sign-in, used by both logins."""

import json
import logging
import secrets
import time
from dataclasses import dataclass

import redis
from fastapi import Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.auth.okta_client import (
    OktaTokens,
    buildSignInUrl,
    exchangeCodeForTokens,
    fetchProfile,
)
from app.auth.okta_logins import OktaLogin
from app.config import loadSettings
from app.core.security import VerifiedPerson, verifyAccessToken, verifyIdToken
from app.database import openRedis
from app.exceptions import (
    LoginFailedError,
    NotAuthenticatedError,
    ServiceUnavailableError,
)
from app.models import AccountRole
from app.schemas.account import SignInResponse
from app.services import account_service

logger = logging.getLogger(__name__)

LOGIN_ATTEMPT_SECONDS = 600
REDIS_ERROR_MESSAGE = "Sign-in is unavailable right now. Try again shortly."
START_AGAIN_MESSAGE = "This sign-in is no longer valid. Start again."
NOT_VERIFIED_MESSAGE = "The sign-in couldn't be verified. Start again."
REFUSED_MESSAGE = "Okta didn't complete the sign-in. Check that your account has access, then try again."


@dataclass(frozen=True)
class LoginAttempt:
    """The one-time secret values of a sign-in that has started but not finished."""

    # Proves that Okta's answer belongs to this browser.
    state: str
    # Proves that the ID token belongs to this sign-in.
    nonce: str
    # Proves to Okta that we are the app that started the sign-in (PKCE).
    codeVerifier: str


def createLoginAttempt() -> LoginAttempt:
    """Create a sign-in with new random values.

    Returns:
        The new sign-in.
    """
    return LoginAttempt(
        state=secrets.token_urlsafe(32),
        nonce=secrets.token_urlsafe(32),
        codeVerifier=secrets.token_urlsafe(32),
    )


def buildRedisKey(role: AccountRole, state: str) -> str:
    """Build the name under which Redis stores a sign-in.

    Args:
        role: The login, so that user and admin sign-ins never mix.
        state: The state value of the sign-in.

    Returns:
        The Redis key.
    """
    return f"blog:login:{role.value}:{state}"


def saveLoginAttempt(role: AccountRole, loginAttempt: LoginAttempt) -> None:
    """Remember a started sign-in for ten minutes.

    Args:
        role: The login being used.
        loginAttempt: The sign-in to remember.

    Raises:
        ServiceUnavailableError: If Redis can't be reached.
    """
    redisKey = buildRedisKey(role, loginAttempt.state)
    savedText = json.dumps({"nonce": loginAttempt.nonce, "codeVerifier": loginAttempt.codeVerifier})
    try:
        openRedis().set(redisKey, savedText, ex=LOGIN_ATTEMPT_SECONDS)
    except redis.RedisError as error:
        raise ServiceUnavailableError(REDIS_ERROR_MESSAGE) from error


def takeLoginAttempt(role: AccountRole, state: str) -> LoginAttempt | None:
    """Read a started sign-in and delete it, so that it works only once.

    Args:
        role: The login being used.
        state: The state value that Okta sent back.

    Returns:
        The sign-in, or None if it is unknown, too old or already used.

    Raises:
        ServiceUnavailableError: If Redis can't be reached.
    """
    try:
        savedText = openRedis().getdel(buildRedisKey(role, state))
    except redis.RedisError as error:
        raise ServiceUnavailableError(REDIS_ERROR_MESSAGE) from error

    if savedText is None:
        return None
    savedValues = json.loads(savedText)
    return LoginAttempt(state=state, nonce=savedValues["nonce"], codeVerifier=savedValues["codeVerifier"])


def startSignIn(oktaLogin: OktaLogin) -> RedirectResponse:
    """Remember a new sign-in and send the browser to Okta.

    Args:
        oktaLogin: The login to use.

    Returns:
        The redirect to Okta.

    Raises:
        ServiceUnavailableError: If this login isn't configured or Redis is unreachable.
    """
    if not oktaLogin.canStartSignIn():
        raise ServiceUnavailableError(f"The {oktaLogin.role.value} login isn't configured yet.")

    loginAttempt = createLoginAttempt()
    saveLoginAttempt(oktaLogin.role, loginAttempt)

    signInUrl = buildSignInUrl(oktaLogin, loginAttempt.state, loginAttempt.nonce, loginAttempt.codeVerifier)
    response = RedirectResponse(signInUrl, status.HTTP_303_SEE_OTHER)
    # The cookie ties this sign-in to this browser. It never gives access to anything.
    response.set_cookie(
        key=buildCookieName(oktaLogin),
        value=loginAttempt.state,
        path=buildCookiePath(oktaLogin),
        max_age=LOGIN_ATTEMPT_SECONDS,
        httponly=True,
        secure=loadSettings().usesHttps(),
        samesite="lax",
    )
    return response


def buildCookieName(oktaLogin: OktaLogin) -> str:
    """Name the cookie of a started sign-in.

    Args:
        oktaLogin: The login being used.

    Returns:
        The cookie name.
    """
    return f"blog_{oktaLogin.role.value}_login"


def buildCookiePath(oktaLogin: OktaLogin) -> str:
    """Limit the cookie to the addresses of one login.

    Args:
        oktaLogin: The login being used.

    Returns:
        The cookie path.
    """
    return f"/auth/{oktaLogin.role.value}"


def checkTokens(oktaLogin: OktaLogin, oktaTokens: OktaTokens, expectedNonce: str) -> VerifiedPerson:
    """Check that both tokens are valid and belong to the same person.

    Args:
        oktaLogin: The login being used.
        oktaTokens: The tokens from Okta.
        expectedNonce: The one-time value created when the sign-in started.

    Returns:
        The person who signed in.

    Raises:
        LoginFailedError: If a token is invalid.
        NotAllowedError: If an administrator lacks the required group.
        ServiceUnavailableError: If Okta is unreachable.
    """
    try:
        signedInUserId = verifyIdToken(oktaLogin, oktaTokens.idToken, expectedNonce)
        verifiedPerson = verifyAccessToken(oktaLogin, oktaTokens.accessToken)
    except NotAuthenticatedError as error:
        logger.warning("A %s sign-in returned an invalid token", oktaLogin.role.value)
        raise LoginFailedError(NOT_VERIFIED_MESSAGE) from error
    if signedInUserId != verifiedPerson.oktaUserId:
        raise LoginFailedError(NOT_VERIFIED_MESSAGE)
    return verifiedPerson


def finishSignIn(
    oktaLogin: OktaLogin, request: Request, database: Session, code: str, state: str, oktaError: str
) -> JSONResponse:
    """Check Okta's answer and return an access token for this login.

    Args:
        oktaLogin: The login whose callback was called.
        request: The callback request.
        database: The database session.
        code: Okta's one-time code.
        state: The state value that Okta sent back.
        oktaError: Okta's error code. Empty when the sign-in worked.

    Returns:
        The access token and who it belongs to.

    Raises:
        LoginFailedError: If the sign-in is unknown, already used, from
            another browser, refused by Okta or can't be verified.
        NotAllowedError: If an administrator lacks the required group.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    # Step 1: the answer must belong to a sign-in that this browser started.
    cookieState = request.cookies.get(buildCookieName(oktaLogin), "")
    if state == "" or not secrets.compare_digest(cookieState.encode(), state.encode()):
        raise LoginFailedError(START_AGAIN_MESSAGE)
    loginAttempt = takeLoginAttempt(oktaLogin.role, state)
    if loginAttempt is None:
        raise LoginFailedError(START_AGAIN_MESSAGE)

    # Step 2: Okta must have accepted the person.
    if oktaError != "" or code == "":
        logger.warning("Okta refused a %s sign-in: %r", oktaLogin.role.value, oktaError[:80])
        raise LoginFailedError(REFUSED_MESSAGE)

    # Step 3: get the tokens and check them.
    oktaTokens = exchangeCodeForTokens(oktaLogin, code, loginAttempt.codeVerifier)
    verifiedPerson = checkTokens(oktaLogin, oktaTokens, loginAttempt.nonce)

    # Step 4: save the account.
    profile = fetchProfile(oktaLogin, oktaTokens.accessToken, verifiedPerson.oktaUserId)
    account = account_service.findOrCreateAccount(database, verifiedPerson, profile.name, profile.email)

    # Step 5: return the token.
    secondsLeft = verifiedPerson.tokenExpiresAt - int(time.time())
    signInResponse = SignInResponse(
        access_token=oktaTokens.accessToken,
        expires_in=max(secondsLeft, 0),
        role=account.role,
        display_name=account.display_name,
    )
    response = JSONResponse(signInResponse.model_dump())
    response.delete_cookie(buildCookieName(oktaLogin), path=buildCookiePath(oktaLogin))
    return response
