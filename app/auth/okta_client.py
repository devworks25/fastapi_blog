"""Every call that the blog makes to Okta."""

import base64
import hashlib
import logging
from dataclasses import dataclass, field
from urllib.parse import urlencode

import httpx
import jwt

from app.auth.okta_logins import OktaLogin
from app.core.exceptions import LoginFailedError, ServiceUnavailableError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class OktaTokens:
    """The two tokens Okta returns after a sign-in. They are hidden from logs."""

    accessToken: str = field(repr=False)
    idToken: str = field(repr=False)


@dataclass(frozen=True)
class OktaProfile:
    """A person's name and email. Either can be empty when Okta doesn't send it."""

    name: str = ""
    email: str = ""


def openHttpClient() -> httpx.AsyncClient:
    """Open an HTTP client used to call Okta.

    Returns:
        An HTTP client with a short timeout that does not follow redirects.
    """
    return httpx.AsyncClient(timeout=10, follow_redirects=False)


def hashCodeVerifier(codeVerifier: str) -> str:
    """Hash a code verifier, because Okta gets only the hash at first and the verifier later.

    Args:
        codeVerifier: Proves that we started the sign-in (PKCE).

    Returns:
        The hash in the format that Okta expects, called code challenge.
    """
    verifierHash = hashlib.sha256(codeVerifier.encode()).digest()
    return base64.urlsafe_b64encode(verifierHash).decode().rstrip("=")


class OktaClient:
    """Makes the calls to Okta for one of the logins."""

    def __init__(self, oktaLogin: OktaLogin) -> None:
        """Remember which login the calls are for.

        Args:
            oktaLogin: The login being used.
        """
        self.oktaLogin = oktaLogin

    async def downloadSigningKeys(self) -> dict[str, jwt.PyJWK]:
        """Download the current public keys of one login.

        Returns:
            The public keys by key ID.

        Raises:
            ServiceUnavailableError: If Okta can't be reached or answers badly.
        """
        signingKeys = {}
        try:
            async with openHttpClient() as httpClient:
                response = await httpClient.get(self.oktaLogin.buildEndpointUrl("keys"))
            response.raise_for_status()
            for keyData in response.json()["keys"]:
                isSigningKey = keyData.get("use", "sig") == "sig"
                if keyData.get("kty") == "RSA" and isSigningKey:
                    signingKeys[keyData["kid"]] = jwt.PyJWK(keyData, algorithm="RS256")
        except (httpx.HTTPError, ValueError, KeyError, jwt.PyJWTError) as error:
            raise ServiceUnavailableError("Okta can't be reached right now. Try again shortly.") from error
        return signingKeys

    def buildSignInUrl(self, state: str, nonce: str, codeVerifier: str) -> str:
        """Build the Okta address where the person signs in.

        Args:
            state: Proves that Okta's answer belongs to this browser.
            nonce: Proves that the ID token belongs to this sign-in.
            codeVerifier: Proves that we started the sign-in (PKCE).

        Returns:
            The address to send the browser to.
        """
        parameters = {
            "client_id": self.oktaLogin.clientId,
            "response_type": "code",
            "scope": self.oktaLogin.scopes,
            "redirect_uri": self.oktaLogin.callbackUrl,
            "state": state,
            "nonce": nonce,
            "code_challenge": hashCodeVerifier(codeVerifier),
            "code_challenge_method": "S256",
        }
        if self.oktaLogin.requiresFreshSignIn:
            parameters["prompt"] = "login"
        return self.oktaLogin.buildEndpointUrl("authorize") + "?" + urlencode(parameters)

    async def exchangeCodeForTokens(
        self, code: str, codeVerifier: str, isInteractionCode: bool = False
    ) -> OktaTokens:
        """Trade Okta's one-time code for tokens.

        Args:
            code: The code from the callback.
            codeVerifier: The secret created when the sign-in started.
            isInteractionCode: True when the code comes from Okta's form in the React app, and
                False when it comes from Okta's own page.

        Returns:
            The tokens, which still have to be checked.

        Raises:
            LoginFailedError: If Okta refuses the code.
            ServiceUnavailableError: If Okta can't be reached or answers badly.
        """
        # Okta has a different name for each kind of code.
        codeField = "interaction_code" if isInteractionCode else "code"
        formData = {
            "grant_type": "interaction_code" if isInteractionCode else "authorization_code",
            codeField: code,
            "redirect_uri": self.oktaLogin.callbackUrl,
            "code_verifier": codeVerifier,
        }
        try:
            async with openHttpClient() as httpClient:
                response = await httpClient.post(
                    self.oktaLogin.buildEndpointUrl("token"),
                    auth=(self.oktaLogin.clientId, self.oktaLogin.clientSecret),
                    data=formData,
                )
            if response.is_client_error:
                raise LoginFailedError("Okta didn't accept the sign-in. Start again.")
            response.raise_for_status()
            tokenData = response.json()
            return OktaTokens(accessToken=tokenData["access_token"], idToken=tokenData["id_token"])
        except (httpx.HTTPError, ValueError, KeyError) as error:
            raise ServiceUnavailableError("Okta can't be reached right now. Try again shortly.") from error

    async def fetchProfile(self, accessToken: str, oktaUserId: str) -> OktaProfile:
        """Ask Okta for the person's name and email.

        They are only displayed and never decide who has access, so a failure
        here doesn't stop the sign-in.

        Args:
            accessToken: The checked access token.
            oktaUserId: The person the answer must be about.

        Returns:
            The profile. It is empty when Okta sends nothing usable.
        """
        requestHeaders = {"Authorization": f"Bearer {accessToken}"}
        try:
            async with openHttpClient() as httpClient:
                response = await httpClient.get(
                    self.oktaLogin.buildEndpointUrl("userinfo"), headers=requestHeaders
                )
            response.raise_for_status()
            profileData = response.json()
        except (httpx.HTTPError, ValueError):
            logger.warning("Okta didn't return a profile for a %s sign-in", self.oktaLogin.role.value)
            return OktaProfile()

        if profileData.get("sub") != oktaUserId:
            logger.warning(
                "Okta returned another person's profile for a %s sign-in", self.oktaLogin.role.value
            )
            return OktaProfile()
        return OktaProfile(name=profileData.get("name") or "", email=profileData.get("email") or "")
