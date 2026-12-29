"""Verification of Okta tokens against the realm that is supposed to have issued them."""

import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt

from ..core.connections import openHttpClient
from ..core.errors import NotAllowedError, NotAuthenticatedError, ServiceUnavailableError
from ..db.models import AccountRole
from .realms import OktaRealm

CLOCK_LEEWAY_SECONDS = 60
KEY_LIFETIME_SECONDS = 3600
KEY_REFRESH_PAUSE_SECONDS = 30
FRESH_LOGIN_SECONDS = 300
INVALID_TOKEN_MESSAGE = "The access token is missing, expired or not valid here."


@dataclass(frozen=True)
class Identity:
    """The verified person behind a request."""

    role: AccountRole
    issuer: str
    oktaUserId: str
    username: str
    groups: tuple[str, ...]
    expiresAt: int


@dataclass
class SigningKeyStore:
    """Caches each issuer's public signing keys."""

    keysByIssuer: dict[str, dict[str, jwt.PyJWK]] = field(default_factory=dict)
    fetchTimes: dict[str, float] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def fetchSigningKey(self, realm: OktaRealm, keyId: str) -> jwt.PyJWK:
        """Find the public key that signed a token, asking Okta when needed.

        An unknown key triggers a new download, at most once per pause, so
        that key rotation works and made-up key IDs can't flood Okta.

        Args:
            realm: The login whose issuer must own the key.
            keyId: The "kid" value from the token header.

        Returns:
            The matching public key.

        Raises:
            NotAuthenticatedError: If the issuer has no such key.
            ServiceUnavailableError: If the keys can't be downloaded.
        """
        with self.lock:
            age = time.monotonic() - self.fetchTimes.get(realm.issuer, float("-inf"))
            key = self.keysByIssuer.get(realm.issuer, {}).get(keyId)
            isStale = age > KEY_LIFETIME_SECONDS
            if isStale or (key is None and age > KEY_REFRESH_PAUSE_SECONDS):
                self.keysByIssuer[realm.issuer] = self.downloadKeys(realm)
                self.fetchTimes[realm.issuer] = time.monotonic()
                key = self.keysByIssuer[realm.issuer].get(keyId)
        if key is None:
            raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)
        return key

    def downloadKeys(self, realm: OktaRealm) -> dict[str, jwt.PyJWK]:
        """Download an issuer's current public keys.

        Args:
            realm: The login whose issuer to ask.

        Returns:
            The RSA signing keys by key ID.

        Raises:
            ServiceUnavailableError: If Okta can't be reached or answers badly.
        """
        try:
            response = openHttpClient().get(realm.endpointUrl("keys"))
            response.raise_for_status()
            return {
                entry["kid"]: jwt.PyJWK(entry, algorithm="RS256")
                for entry in response.json()["keys"]
                if entry.get("kty") == "RSA" and entry.get("use", "sig") == "sig"
            }
        except (httpx.HTTPError, ValueError, KeyError, jwt.PyJWTError) as error:
            raise ServiceUnavailableError("Okta can't be reached right now. Try again shortly.") from error


@dataclass
class TokenVerifier:
    """Checks tokens for exactly one realm at a time."""

    keyStore: SigningKeyStore = field(default_factory=SigningKeyStore)

    def verifyAccessToken(self, realm: OktaRealm, token: str) -> Identity:
        """Check an access token and, for administrators, the group membership.

        Args:
            realm: The login that protects the requested address.
            token: The access token to check.

        Returns:
            The verified identity.

        Raises:
            NotAuthenticatedError: If the token is invalid or belongs to the other login.
            NotAllowedError: If the token is valid but lacks the required group.
            ServiceUnavailableError: If this login isn't configured or Okta is unreachable.
        """
        claims = self.decodeToken(realm, token, realm.audience, ["exp", "iat", "iss", "aud", "sub", "cid", "uid"])
        if claims["cid"] != realm.clientId:
            raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)
        groups = claims.get("groups", [])
        groups = tuple(groups) if isinstance(groups, list) else ()
        if realm.requiredGroup and realm.requiredGroup not in groups:
            raise NotAllowedError("This area is for blog administrators only.")
        return Identity(
            role=realm.role,
            issuer=realm.issuer,
            oktaUserId=str(claims["uid"]),
            username=str(claims["sub"]),
            groups=groups,
            expiresAt=int(claims["exp"]),
        )

    def verifyIdToken(self, realm: OktaRealm, token: str, nonce: str) -> dict[str, Any]:
        """Check the ID token returned at the end of a sign-in.

        Args:
            realm: The login that was used.
            token: The ID token.
            nonce: The one-time value sent when the sign-in started.

        Returns:
            The verified claims, such as name and email.

        Raises:
            NotAuthenticatedError: If the token is invalid, replayed, or not
                from a recent sign-in when the realm requires one.
            ServiceUnavailableError: If Okta is unreachable.
        """
        claims = self.decodeToken(realm, token, realm.clientId, ["exp", "iat", "iss", "aud", "sub", "nonce"])
        if not secrets.compare_digest(str(claims["nonce"]).encode(), nonce.encode()):
            raise NotAuthenticatedError("The sign-in response doesn't match the request.")
        if realm.requiresFreshLogin:
            signedInAt = claims.get("auth_time")
            if not isinstance(signedInAt, int) or time.time() - signedInAt > FRESH_LOGIN_SECONDS:
                raise NotAuthenticatedError("Administrators have to sign in again with Okta.")
        return claims

    def decodeToken(self, realm: OktaRealm, token: str, audience: str, requiredClaims: list[str]) -> dict[str, Any]:
        """Verify a token's signature, issuer, audience and lifetime.

        Args:
            realm: The login the token must come from.
            token: The encoded token.
            audience: The only accepted audience.
            requiredClaims: Claims that must be present.

        Returns:
            The verified claims.

        Raises:
            NotAuthenticatedError: If any check fails.
            ServiceUnavailableError: If this login isn't configured or Okta is unreachable.
        """
        if not realm.isConfigured():
            raise ServiceUnavailableError(f"Sign-in for the {realm.role.value} area isn't configured yet.")
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") != "RS256":
                raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE)
            return jwt.decode(
                token,
                self.keyStore.fetchSigningKey(realm, str(header.get("kid", ""))),
                algorithms=["RS256"],
                audience=audience,
                issuer=realm.issuer,
                leeway=CLOCK_LEEWAY_SECONDS,
                options={"require": requiredClaims},
            )
        except jwt.PyJWTError as error:
            raise NotAuthenticatedError(INVALID_TOKEN_MESSAGE) from error


tokenVerifier = TokenVerifier()
