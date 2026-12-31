"""Checks that a token was really issued by Okta, and for the right login."""

import secrets
import time
from dataclasses import dataclass, field
from typing import Any

import jwt

from app.auth.okta_client import OktaClient
from app.auth.okta_logins import ROLE_SCOPES, OktaLogin
from app.core.exceptions import (
    NotAllowedError,
    NotAuthenticatedError,
    ServiceUnavailableError,
)
from app.models import AccountRole

ALLOWED_CLOCK_DIFFERENCE_SECONDS = 60
KEY_LIFETIME_SECONDS = 3600
KEY_DOWNLOAD_PAUSE_SECONDS = 30
FRESH_SIGN_IN_SECONDS = 300
INVALID_TOKEN_MESSAGE = "The access token is missing, expired or not valid here."
GROUP_MISSING_MESSAGES = {
    AccountRole.admin: "This area is for blog administrators only.",
    AccountRole.agent: "This login is for blog agents only.",
}


@dataclass(frozen=True)
class VerifiedPerson:
    """The person a checked access token belongs to."""

    role: AccountRole
    issuer: str
    oktaUserId: str
    username: str
    tokenExpiresAt: int


@dataclass
class SigningKeyCache:
    """Remembers Okta's public keys, so that not every request has to download them."""

    keysByIssuer: dict[str, dict[str, jwt.PyJWK]] = field(default_factory=dict)
    downloadTimes: dict[str, float] = field(default_factory=dict)

    async def findKey(self, oktaLogin: OktaLogin, keyId: str) -> jwt.PyJWK:
        """Find the public key that belongs to a token.

        Args:
            oktaLogin: The login the token must come from.
            keyId: The key ID ("kid") from the token.

        Returns:
            The public key.

        Raises:
            NotAuthenticatedError: If this login has no such key.
            ServiceUnavailableError: If the keys can't be downloaded.
        """
        if self.needsDownload(oktaLogin.issuer, keyId):
            self.keysByIssuer[oktaLogin.issuer] = await OktaClient(oktaLogin).downloadSigningKeys()
            self.downloadTimes[oktaLogin.issuer] = time.monotonic()

        signingKey = self.keysByIssuer[oktaLogin.issuer].get(keyId)
        if signingKey is None:
            raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)
        return signingKey

    def needsDownload(self, issuer: str, keyId: str) -> bool:
        """Decide whether to ask Okta for its current keys.

        Args:
            issuer: The Okta server that owns the keys.
            keyId: The key we are looking for.

        Returns:
            True when there are no keys yet, they are old, or the key is unknown.
        """
        if issuer not in self.downloadTimes:
            return True
        secondsSinceDownload = time.monotonic() - self.downloadTimes[issuer]
        if secondsSinceDownload > KEY_LIFETIME_SECONDS:
            return True
        # An unknown key can mean that Okta has new keys. The pause stops
        # made-up key IDs from causing a download on every request.
        isUnknownKey = keyId not in self.keysByIssuer[issuer]
        return isUnknownKey and secondsSinceDownload > KEY_DOWNLOAD_PAUSE_SECONDS


signingKeyCache = SigningKeyCache()


async def decodeToken(
    oktaLogin: OktaLogin, token: str, audience: str, requiredClaims: list[str]
) -> dict[str, Any]:
    """Check a token's signature, issuer, audience and expiry time.

    Args:
        oktaLogin: The login the token must come from.
        token: The token.
        audience: Who the token must be meant for.
        requiredClaims: The values that must be in the token.

    Returns:
        The values in the token, called claims.

    Raises:
        NotAuthenticatedError: If any check fails.
        ServiceUnavailableError: If this login isn't configured or Okta is unreachable.
    """
    if not oktaLogin.canCheckTokens():
        raise ServiceUnavailableError(f"The {oktaLogin.role.value} login isn't configured yet.")
    try:
        tokenHeader = jwt.get_unverified_header(token)
        if tokenHeader.get("alg") != "RS256":
            raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)
        signingKey = await signingKeyCache.findKey(oktaLogin, str(tokenHeader.get("kid", "")))
        return jwt.decode(
            token,
            signingKey,
            algorithms=["RS256"],
            audience=audience,
            issuer=oktaLogin.issuer,
            leeway=ALLOWED_CLOCK_DIFFERENCE_SECONDS,
            options={"require": requiredClaims},
        )
    except jwt.PyJWTError as error:
        raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE) from error


async def verifyAccessToken(oktaLogin: OktaLogin, accessToken: str) -> VerifiedPerson:
    """Check an access token. Administrators and agents must also be in their group.

    Args:
        oktaLogin: The login that protects the endpoint.
        accessToken: The access token.

    Returns:
        The person the token belongs to.

    Raises:
        NotAuthenticatedError: If the token is invalid or belongs to another login.
        NotAllowedError: If the token is valid but the required group is missing.
        ServiceUnavailableError: If this login isn't configured or Okta is unreachable.
    """
    requiredClaims = ["exp", "iat", "iss", "aud", "sub", "cid", "uid", "scp"]
    claims = await decodeToken(oktaLogin, accessToken, oktaLogin.audience, requiredClaims)

    # "cid" is the client ID of the Okta application that asked for the token.
    if claims["cid"] != oktaLogin.clientId:
        raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)

    # "scp" lists the scopes. Only tokens of the administrator login have the admin scope, and
    # only tokens of the agent login have the agent scope, so a token never works for another login.
    if not isinstance(claims["scp"], list):
        raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)
    if ROLE_SCOPES.intersection(claims["scp"]) != oktaLogin.listRoleScopes():
        raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)

    if oktaLogin.requiredGroup is not None:
        groups = claims.get("groups")
        if not isinstance(groups, list) or oktaLogin.requiredGroup not in groups:
            raise NotAllowedError(GROUP_MISSING_MESSAGES[oktaLogin.role])

    return VerifiedPerson(
        role=oktaLogin.role,
        issuer=oktaLogin.issuer,
        oktaUserId=str(claims["uid"]),
        username=str(claims["sub"]),
        tokenExpiresAt=int(claims["exp"]),
    )


async def verifyIdToken(oktaLogin: OktaLogin, idToken: str, expectedNonce: str) -> str:
    """Check the ID token that Okta returns at the end of a sign-in.

    Args:
        oktaLogin: The login that was used.
        idToken: The ID token.
        expectedNonce: The one-time value created when the sign-in started.

    Returns:
        The Okta user ID of the person who signed in.

    Raises:
        NotAuthenticatedError: If the token is invalid, belongs to another
            sign-in, or is too old for an administrator.
        ServiceUnavailableError: If Okta is unreachable.
    """
    requiredClaims = ["exp", "iat", "iss", "aud", "sub", "nonce"]
    claims = await decodeToken(oktaLogin, idToken, oktaLogin.clientId, requiredClaims)

    receivedNonce = str(claims["nonce"])
    if not secrets.compare_digest(receivedNonce.encode(), expectedNonce.encode()):
        raise NotAuthenticatedError("The sign-in response doesn't match the request.")

    if oktaLogin.requiresFreshSignIn:
        signedInAt = claims.get("auth_time")
        if not isinstance(signedInAt, int) or time.time() - signedInAt > FRESH_SIGN_IN_SECONDS:
            raise NotAuthenticatedError("Administrators have to sign in again with Okta.")
    return str(claims["sub"])
