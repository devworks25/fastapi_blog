"""Every call that the blog makes to Okta."""

import base64
import hashlib
import logging
from dataclasses import dataclass, field
from functools import lru_cache
from urllib.parse import urlencode

import httpx
import jwt

from app.auth.okta_logins import OktaLogin
from app.exceptions import LoginFailedError, ServiceUnavailableError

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


@lru_cache(maxsize=1)
def openHttpClient() -> httpx.Client:
    """Open the shared HTTP client used to call Okta.

    Returns:
        An HTTP client with a short timeout that does not follow redirects.
    """
    return httpx.Client(timeout=10, follow_redirects=False)


def downloadSigningKeys(oktaLogin: OktaLogin) -> dict[str, jwt.PyJWK]:
    """Download the current public keys of one login.

    Args:
        oktaLogin: The login whose keys to download.

    Returns:
        The public keys by key ID.

    Raises:
        ServiceUnavailableError: If Okta can't be reached or answers badly.
    """
    signingKeys = {}
    try:
        response = openHttpClient().get(oktaLogin.buildEndpointUrl("keys"))
        response.raise_for_status()
        for keyData in response.json()["keys"]:
            isSigningKey = keyData.get("use", "sig") == "sig"
            if keyData.get("kty") == "RSA" and isSigningKey:
                signingKeys[keyData["kid"]] = jwt.PyJWK(keyData, algorithm="RS256")
    except (httpx.HTTPError, ValueError, KeyError, jwt.PyJWTError) as error:
        raise ServiceUnavailableError("Okta can't be reached right now. Try again shortly.") from error
    return signingKeys


def buildSignInUrl(oktaLogin: OktaLogin, state: str, nonce: str, codeVerifier: str) -> str:
    """Build the Okta address where the person signs in.

    Args:
        oktaLogin: The login being used.
        state: Proves that Okta's answer belongs to this browser.
        nonce: Proves that the ID token belongs to this sign-in.
        codeVerifier: Proves that we started the sign-in (PKCE).

    Returns:
        The address to send the browser to.
    """
    # Okta gets only a hash of the code verifier now, and the verifier itself later.
    verifierHash = hashlib.sha256(codeVerifier.encode()).digest()
    codeChallenge = base64.urlsafe_b64encode(verifierHash).decode().rstrip("=")
    parameters = {
        "client_id": oktaLogin.clientId,
        "response_type": "code",
        "scope": "openid profile email",
        "redirect_uri": oktaLogin.callbackUrl,
        "state": state,
        "nonce": nonce,
        "code_challenge": codeChallenge,
        "code_challenge_method": "S256",
    }
    if oktaLogin.requiresFreshSignIn:
        parameters["prompt"] = "login"
    return oktaLogin.buildEndpointUrl("authorize") + "?" + urlencode(parameters)


def exchangeCodeForTokens(oktaLogin: OktaLogin, code: str, codeVerifier: str) -> OktaTokens:
    """Trade Okta's one-time code for tokens.

    Args:
        oktaLogin: The login being used.
        code: The code from the callback.
        codeVerifier: The secret created when the sign-in started.

    Returns:
        The tokens, which still have to be checked.

    Raises:
        LoginFailedError: If Okta refuses the code.
        ServiceUnavailableError: If Okta can't be reached or answers badly.
    """
    formData = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": oktaLogin.callbackUrl,
        "code_verifier": codeVerifier,
    }
    try:
        response = openHttpClient().post(
            oktaLogin.buildEndpointUrl("token"),
            auth=(oktaLogin.clientId, oktaLogin.clientSecret),
            data=formData,
        )
        if response.is_client_error:
            raise LoginFailedError("Okta didn't accept the sign-in. Start again.")
        response.raise_for_status()
        tokenData = response.json()
        return OktaTokens(accessToken=tokenData["access_token"], idToken=tokenData["id_token"])
    except (httpx.HTTPError, ValueError, KeyError) as error:
        raise ServiceUnavailableError("Okta can't be reached right now. Try again shortly.") from error


def fetchProfile(oktaLogin: OktaLogin, accessToken: str, oktaUserId: str) -> OktaProfile:
    """Ask Okta for the person's name and email.

    They are only displayed and never decide who has access, so a failure
    here doesn't stop the sign-in.

    Args:
        oktaLogin: The login being used.
        accessToken: The checked access token.
        oktaUserId: The person the answer must be about.

    Returns:
        The profile. It is empty when Okta sends nothing usable.
    """
    requestHeaders = {"Authorization": f"Bearer {accessToken}"}
    try:
        response = openHttpClient().get(oktaLogin.buildEndpointUrl("userinfo"), headers=requestHeaders)
        response.raise_for_status()
        profileData = response.json()
    except (httpx.HTTPError, ValueError):
        logger.warning("Okta didn't return a profile for a %s sign-in", oktaLogin.role.value)
        return OktaProfile()

    if profileData.get("sub") != oktaUserId:
        logger.warning("Okta returned another person's profile for a %s sign-in", oktaLogin.role.value)
        return OktaProfile()
    return OktaProfile(name=profileData.get("name") or "", email=profileData.get("email") or "")
