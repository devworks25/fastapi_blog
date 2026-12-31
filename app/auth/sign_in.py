"""The steps of an Okta sign-in, used by all logins."""

import json
import logging
import secrets
import time
from dataclasses import dataclass

import redis
from fastapi import Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.okta_client import (
    OktaClient,
    OktaTokens,
    hashCodeVerifier,
)
from app.auth.okta_logins import OktaLogin
from app.core.config import getSettings
from app.core.database import openRedis
from app.core.exceptions import (
    LoginFailedError,
    NotAuthenticatedError,
    ServiceUnavailableError,
)
from app.core.security import VerifiedPerson, verifyAccessToken, verifyIdToken
from app.schemas.account import SignInResponse, SignUpFormResponse
from app.services.account_service import AccountService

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


class SignInService:
    """Runs the sign-in of one of the logins, from the first redirect to the finished token."""

    def __init__(self, oktaLogin: OktaLogin, session: AsyncSession) -> None:
        """Create what a sign-in needs.

        Args:
            oktaLogin: The login to use.
            session: The database session.
        """
        self.oktaLogin = oktaLogin
        self.oktaClient = OktaClient(oktaLogin)
        self.accountService = AccountService(session)

    async def startSignIn(self) -> RedirectResponse:
        """Remember a new sign-in and send the browser to Okta.

        Returns:
            The redirect to Okta.

        Raises:
            ServiceUnavailableError: If this login isn't configured or Redis is unreachable.
        """
        loginAttempt = await self.startLoginAttempt()
        signInUrl = self.oktaClient.buildSignInUrl(
            loginAttempt.state, loginAttempt.nonce, loginAttempt.codeVerifier
        )
        response = RedirectResponse(signInUrl, status.HTTP_303_SEE_OTHER)
        self.setLoginCookie(response, loginAttempt)
        return response

    async def startSignUpForm(self) -> JSONResponse:
        """Remember a new sign-in and describe it for Okta's form in the React app.

        The form sends the person's details to Okta directly. It then opens the callback with an
        interaction code, which only this browser and this backend can turn into tokens.

        Returns:
            The values for the form.

        Raises:
            ServiceUnavailableError: If this login isn't configured or Redis is unreachable.
        """
        loginAttempt = await self.startLoginAttempt()
        signUpForm = SignUpFormResponse(
            issuer=self.oktaLogin.issuer,
            client_id=self.oktaLogin.clientId,
            redirect_uri=self.oktaLogin.callbackUrl,
            scopes=self.oktaLogin.scopes.split(),
            state=loginAttempt.state,
            nonce=loginAttempt.nonce,
            code_challenge=hashCodeVerifier(loginAttempt.codeVerifier),
        )
        response = JSONResponse(signUpForm.model_dump())
        self.setLoginCookie(response, loginAttempt)
        return response

    async def startLoginAttempt(self) -> LoginAttempt:
        """Create a sign-in and remember it.

        Returns:
            The new sign-in.

        Raises:
            ServiceUnavailableError: If this login isn't configured or Redis is unreachable.
        """
        if not self.oktaLogin.canStartSignIn():
            raise ServiceUnavailableError(f"The {self.oktaLogin.role.value} login isn't configured yet.")
        loginAttempt = createLoginAttempt()
        await self.saveLoginAttempt(loginAttempt)
        return loginAttempt

    def setLoginCookie(self, response: Response, loginAttempt: LoginAttempt) -> None:
        """Tie a started sign-in to this browser.

        Args:
            response: The answer that carries the cookie.
            loginAttempt: The started sign-in.
        """
        # The cookie ties this sign-in to this browser. It never gives access to anything.
        response.set_cookie(
            key=self.buildCookieName(),
            value=loginAttempt.state,
            path=self.buildCookiePath(),
            max_age=LOGIN_ATTEMPT_SECONDS,
            httponly=True,
            secure=getSettings().usesHttps(),
            samesite="lax",
        )

    async def finishSignIn(
        self, request: Request, code: str, state: str, oktaError: str, interactionCode: str = ""
    ) -> JSONResponse:
        """Check Okta's answer and return an access token for this login.

        Args:
            request: The callback request.
            code: Okta's one-time code.
            state: The state value that Okta sent back.
            oktaError: Okta's error code. Empty when the sign-in worked.
            interactionCode: The one-time code of Okta's form in the React app, instead of code.

        Returns:
            The access token and who it belongs to.

        Raises:
            LoginFailedError: If the sign-in is unknown, already used, from
                another browser, refused by Okta or can't be verified.
            NotAllowedError: If an administrator lacks the required group.
            ServiceUnavailableError: If Redis or Okta is unreachable.
        """
        # Step 1: the answer must belong to a sign-in that this browser started.
        cookieState = request.cookies.get(self.buildCookieName(), "")
        if state == "" or not secrets.compare_digest(cookieState.encode(), state.encode()):
            raise LoginFailedError(START_AGAIN_MESSAGE)
        loginAttempt = await self.takeLoginAttempt(state)
        if loginAttempt is None:
            raise LoginFailedError(START_AGAIN_MESSAGE)

        # Step 2: Okta must have accepted the person.
        if oktaError != "" or (code == "" and interactionCode == ""):
            logger.warning("Okta refused a %s sign-in: %r", self.oktaLogin.role.value, oktaError[:80])
            raise LoginFailedError(REFUSED_MESSAGE)

        # Step 3: get the tokens and check them.
        oktaTokens = await self.oktaClient.exchangeCodeForTokens(
            code or interactionCode, loginAttempt.codeVerifier, isInteractionCode=code == ""
        )
        verifiedPerson = await self.checkTokens(oktaTokens, loginAttempt.nonce)

        # Step 4: save the account.
        profile = await self.oktaClient.fetchProfile(oktaTokens.accessToken, verifiedPerson.oktaUserId)
        account = await self.accountService.findOrCreateAccount(verifiedPerson, profile.name, profile.email)

        # Step 5: return the token.
        secondsLeft = verifiedPerson.tokenExpiresAt - int(time.time())
        signInResponse = SignInResponse(
            access_token=oktaTokens.accessToken,
            expires_in=max(secondsLeft, 0),
            role=account.role,
            display_name=account.display_name,
        )
        response = JSONResponse(signInResponse.model_dump())
        response.delete_cookie(self.buildCookieName(), path=self.buildCookiePath())
        return response

    async def checkTokens(self, oktaTokens: OktaTokens, expectedNonce: str) -> VerifiedPerson:
        """Check that both tokens are valid and belong to the same person.

        Args:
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
            signedInUserId = await verifyIdToken(self.oktaLogin, oktaTokens.idToken, expectedNonce)
            verifiedPerson = await verifyAccessToken(self.oktaLogin, oktaTokens.accessToken)
        except NotAuthenticatedError as error:
            logger.warning("A %s sign-in returned an invalid token", self.oktaLogin.role.value)
            raise LoginFailedError(NOT_VERIFIED_MESSAGE) from error
        if signedInUserId != verifiedPerson.oktaUserId:
            raise LoginFailedError(NOT_VERIFIED_MESSAGE)
        return verifiedPerson

    async def saveLoginAttempt(self, loginAttempt: LoginAttempt) -> None:
        """Remember a started sign-in for ten minutes.

        Args:
            loginAttempt: The sign-in to remember.

        Raises:
            ServiceUnavailableError: If Redis can't be reached.
        """
        redisKey = self.buildRedisKey(loginAttempt.state)
        savedText = json.dumps({"nonce": loginAttempt.nonce, "codeVerifier": loginAttempt.codeVerifier})
        try:
            await openRedis().set(redisKey, savedText, ex=LOGIN_ATTEMPT_SECONDS)
        except redis.RedisError as error:
            raise ServiceUnavailableError(REDIS_ERROR_MESSAGE) from error

    async def takeLoginAttempt(self, state: str) -> LoginAttempt | None:
        """Read a started sign-in and delete it, so that it works only once.

        Args:
            state: The state value that Okta sent back.

        Returns:
            The sign-in, or None if it is unknown, too old or already used.

        Raises:
            ServiceUnavailableError: If Redis can't be reached.
        """
        try:
            savedText = await openRedis().getdel(self.buildRedisKey(state))
        except redis.RedisError as error:
            raise ServiceUnavailableError(REDIS_ERROR_MESSAGE) from error

        if savedText is None:
            return None
        savedValues = json.loads(savedText)
        return LoginAttempt(state=state, nonce=savedValues["nonce"], codeVerifier=savedValues["codeVerifier"])

    def buildRedisKey(self, state: str) -> str:
        """Build the name under which Redis stores a sign-in.

        Args:
            state: The state value of the sign-in.

        Returns:
            The Redis key.
        """
        return f"blog:login:{self.oktaLogin.role.value}:{state}"

    def buildCookieName(self) -> str:
        """Name the cookie of a started sign-in.

        Returns:
            The cookie name.
        """
        return f"blog_{self.oktaLogin.role.value}_login"

    def buildCookiePath(self) -> str:
        """Limit the cookie to the addresses of one login.

        Returns:
            The cookie path.
        """
        return f"/auth/{self.oktaLogin.role.value}"
