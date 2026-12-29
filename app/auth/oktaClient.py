"""Calls to Okta for the authorization code flow with PKCE."""

import base64
import hashlib
import logging
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from ..core.connections import openHttpClient
from ..core.errors import LoginFailedError, ServiceUnavailableError
from .realms import OktaRealm
from .sessions import LoginAttempt, TokenSet

logger = logging.getLogger(__name__)


@dataclass
class OktaClient:
    """Builds Okta addresses and exchanges codes for tokens."""

    def buildAuthorizationUrl(self, realm: OktaRealm, attempt: LoginAttempt) -> str:
        """Build the Okta address where the person signs in.

        Args:
            realm: The login being used.
            attempt: The started sign-in with its one-time values.

        Returns:
            The address to redirect the browser to.
        """
        digest = hashlib.sha256(attempt.codeVerifier.encode()).digest()
        parameters = {
            "client_id": realm.clientId,
            "response_type": "code",
            "scope": "openid profile email",
            "redirect_uri": realm.callbackUrl,
            "state": attempt.state,
            "nonce": attempt.nonce,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256",
        }
        if realm.requiresFreshLogin:
            parameters["prompt"] = "login"
        return f"{realm.endpointUrl('authorize')}?{urlencode(parameters)}"

    def exchangeCode(self, realm: OktaRealm, code: str, codeVerifier: str) -> TokenSet:
        """Trade the one-time code for tokens, server to server.

        Args:
            realm: The login being used.
            code: The code from the callback.
            codeVerifier: The PKCE secret created when the sign-in started.

        Returns:
            The access token and ID token, not yet verified.

        Raises:
            LoginFailedError: If Okta refuses the code.
            ServiceUnavailableError: If Okta can't be reached or answers badly.
        """
        try:
            response = openHttpClient().post(
                realm.endpointUrl("token"),
                auth=(realm.clientId, realm.clientSecret),
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": realm.callbackUrl,
                    "code_verifier": codeVerifier,
                },
            )
            if response.is_client_error:
                raise LoginFailedError("Okta didn't accept the sign-in. Start again.")
            response.raise_for_status()
            answer = response.json()
            return TokenSet(accessToken=answer["access_token"], idToken=answer["id_token"])
        except (httpx.HTTPError, ValueError, KeyError) as error:
            raise ServiceUnavailableError("Okta can't be reached right now. Try again shortly.") from error

    def fetchProfile(self, realm: OktaRealm, accessToken: str, oktaUserId: str) -> dict[str, str]:
        """Ask Okta for the person's name and email.

        Okta leaves both out of the ID token in the authorization code flow.
        They are only shown, never used for access, so a failure is not fatal.

        Args:
            realm: The login being used.
            accessToken: The verified access token.
            oktaUserId: The verified user ID that the answer must match.

        Returns:
            The name and email that Okta supplied. Possibly empty.
        """
        try:
            response = openHttpClient().get(
                realm.endpointUrl("userinfo"), headers={"Authorization": f"Bearer {accessToken}"}
            )
            response.raise_for_status()
            answer = response.json()
        except (httpx.HTTPError, ValueError):
            answer = {}
        if not isinstance(answer, dict) or answer.get("sub") != oktaUserId:
            logger.warning("Okta didn't return a usable profile for a %s sign-in", realm.role.value)
            return {}
        return {name: answer[name] for name in ("name", "email") if isinstance(answer.get(name), str)}

    def buildLogoutUrl(self, realm: OktaRealm, idToken: str, returnUrl: str) -> str:
        """Build the Okta address that also ends the Okta session.

        Args:
            realm: The login being signed out of.
            idToken: The ID token of the ended session.
            returnUrl: Where Okta sends the browser afterwards.

        Returns:
            The address to redirect the browser to.
        """
        parameters = {"id_token_hint": idToken, "post_logout_redirect_uri": returnUrl}
        return f"{realm.endpointUrl('logout')}?{urlencode(parameters)}"


oktaClient = OktaClient()
