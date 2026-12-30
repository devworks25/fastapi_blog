"""Creates new people in Okta, for the sign-up form.

This uses its own small Okta application, which may only add people to the group of the
blog users. It is not the application that people sign in with.
"""

import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

import httpx
import jwt

from app.auth import okta_client
from app.config import getSettings
from app.exceptions import ConflictError, InvalidInputError, ServiceUnavailableError

logger = logging.getLogger(__name__)

CREATE_USERS_SCOPE = "okta.users.manage"
KEY_PROOF_SECONDS = 300
SIGN_UP_UNAVAILABLE_MESSAGE = "Sign-up is unavailable right now. Try again shortly."


@dataclass(frozen=True)
class NewPerson:
    """What Okta needs to know about a new person."""

    firstName: str
    lastName: str
    email: str
    password: str = field(repr=False)


class OktaUserCreator:
    """Adds people to Okta."""

    def __init__(self) -> None:
        """Read the settings of the sign-up application."""
        settings = getSettings()
        self.clientId = settings.okta_signup_client_id
        self.privateKey = settings.okta_signup_private_key.get_secret_value()
        self.userGroupId = settings.okta_user_group_id
        # The address of the Okta account is the issuer without its path.
        issuerParts = urlsplit(settings.okta_issuer)
        self.oktaUrl = f"{issuerParts.scheme}://{issuerParts.netloc}"
        self.hasIssuer = settings.okta_issuer != ""

    def canCreatePeople(self) -> bool:
        """Tell whether there are enough settings to create people.

        Returns:
            True when the issuer, client ID, private key and group ID are set.
        """
        return self.hasIssuer and self.clientId != "" and self.privateKey != "" and self.userGroupId != ""

    async def createPerson(self, newPerson: NewPerson) -> None:
        """Create a person who can sign in as a blog user right away.

        Args:
            newPerson: The person to create.

        Raises:
            ConflictError: If the email address already has an account.
            InvalidInputError: If Okta doesn't accept the password or another value.
            ServiceUnavailableError: If Okta can't be reached or refuses the blog.
        """
        requestBody = {
            "profile": {
                "firstName": newPerson.firstName,
                "lastName": newPerson.lastName,
                "email": newPerson.email,
                "login": newPerson.email,
            },
            "credentials": {"password": {"value": newPerson.password}},
            "groupIds": [self.userGroupId],
        }
        try:
            async with okta_client.openHttpClient() as httpClient:
                accessToken = await self.fetchAccessToken(httpClient)
                response = await httpClient.post(
                    f"{self.oktaUrl}/api/v1/users",
                    params={"activate": "true"},
                    headers={"Authorization": f"Bearer {accessToken}"},
                    json=requestBody,
                )
            if response.status_code == 400:
                self.explainRefusal(response.json())
            response.raise_for_status()
        except (httpx.HTTPError, ValueError, KeyError) as error:
            # The error names the address and the status, but never what the person entered.
            logger.warning("Okta couldn't create a person: %s", error)
            raise ServiceUnavailableError(SIGN_UP_UNAVAILABLE_MESSAGE) from error

    async def fetchAccessToken(self, httpClient: httpx.AsyncClient) -> str:
        """Get a token that allows the blog to create people.

        Args:
            httpClient: The open HTTP client.

        Returns:
            The access token.

        Raises:
            httpx.HTTPError: If Okta can't be reached or refuses the blog.
            KeyError: If the answer has no token.
            ServiceUnavailableError: If the private key in the settings can't be used.
        """
        tokenUrl = f"{self.oktaUrl}/oauth2/v1/token"
        formData = {
            "grant_type": "client_credentials",
            "scope": CREATE_USERS_SCOPE,
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": self.createKeyProof(tokenUrl),
        }
        response = await httpClient.post(tokenUrl, data=formData)
        response.raise_for_status()
        return response.json()["access_token"]

    def createKeyProof(self, tokenUrl: str) -> str:
        """Prove to Okta that the blog has the private key, without sending the key.

        Args:
            tokenUrl: The Okta address that the proof is for.

        Returns:
            A signed token that is valid for five minutes and works once.

        Raises:
            ServiceUnavailableError: If the private key in the settings can't be used.
        """
        now = int(time.time())
        claims = {
            "iss": self.clientId,
            "sub": self.clientId,
            "aud": tokenUrl,
            "iat": now,
            "exp": now + KEY_PROOF_SECONDS,
            "jti": secrets.token_urlsafe(16),
        }
        try:
            signingKey = jwt.PyJWK.from_json(self.privateKey, algorithm="RS256")
            keyHeader = {"kid": signingKey.key_id} if signingKey.key_id else None
            return jwt.encode(claims, signingKey.key, algorithm="RS256", headers=keyHeader)
        except (ValueError, TypeError, AttributeError, jwt.PyJWTError):
            # "from None" keeps the original error, which could show the key, out of the log.
            logger.error("OKTA_SIGNUP_PRIVATE_KEY isn't a private key in the JSON format of Okta")
            raise ServiceUnavailableError(SIGN_UP_UNAVAILABLE_MESSAGE) from None

    def explainRefusal(self, oktaAnswer: dict[str, Any]) -> None:
        """Turn Okta's refusal into an error that helps the person.

        Args:
            oktaAnswer: Okta's answer, which lists its reasons.

        Raises:
            ConflictError: If the email address already has an account.
            InvalidInputError: If Okta doesn't accept a value.
        """
        reasons = [str(cause.get("errorSummary", "")) for cause in oktaAnswer.get("errorCauses", [])]
        for reason in reasons:
            if "already exists" in reason:
                raise ConflictError("This email address already has an account. Sign in instead.")
            if reason.lower().startswith("password"):
                # Okta's own text names the password rules, for example the minimum length.
                raise InvalidInputError(reason.removeprefix("password: "))
        logger.warning("Okta refused a sign-up with the code %s", oktaAnswer.get("errorCode"))
        raise InvalidInputError("Okta didn't accept these details. Check the name and the email address.")
