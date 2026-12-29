"""The complete sign-in flows for both logins, without any pages."""

import time
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app.auth.okta_logins import loadAdminLogin, loadUserLogin
from app.auth.sign_in import startSignIn
from app.config import Settings
from app.core.security import verifyAccessToken
from app.exceptions import ServiceUnavailableError
from tests.fake_okta import FakeOkta


def signIn(client: TestClient, okta: FakeOkta, area: str, **idChanges: object) -> httpx.Response:
    """Run a whole sign-in.

    Args:
        client: The test client.
        okta: The fake Okta.
        area: "user" or "admin".
        **idChanges: ID token claims to replace.

    Returns:
        The callback's response.
    """
    start = client.get(f"/auth/{area}/login")
    assert start.status_code == 303
    return client.get(
        f"/auth/{area}/callback", params=okta.approveLogin(start.headers["location"], **idChanges)
    )


def testUserLoginReturnsUserToken(client: TestClient, okta: FakeOkta) -> None:
    """The returned token opens the user endpoints but no admin endpoint."""
    response = signIn(client, okta, "user")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    assert (result["token_type"], result["role"], result["display_name"]) == ("Bearer", "user", "Person 00u1")
    assert 3500 < result["expires_in"] <= 3600
    headers = {"Authorization": f"Bearer {result['access_token']}"}
    assert client.get("/api/v1/me", headers=headers).json()["email"] == "00u1@mail.example.com"
    assert client.get("/api/v1/admin/me", headers=headers).status_code == 401


def testAdminLoginReturnsAdminToken(client: TestClient, okta: FakeOkta) -> None:
    """The returned token opens the admin endpoints but no user endpoint."""
    result = signIn(client, okta, "admin").json()
    assert result["role"] == "admin"
    headers = {"Authorization": f"Bearer {result['access_token']}"}
    assert client.get("/api/v1/admin/me", headers=headers).status_code == 200
    assert client.get("/api/v1/me", headers=headers).status_code == 401


def testSignInLeavesNoCookie(client: TestClient, okta: FakeOkta) -> None:
    """Cookies never give access. The one for the sign-in is protected and then removed."""
    cookie = client.get("/auth/user/login").headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/auth/user" in cookie
    signIn(client, okta, "user")
    assert dict(client.cookies) == {}
    assert client.get("/api/v1/me").status_code == 401


def testLoginsUseTheirOwnOktaConfiguration(client: TestClient) -> None:
    """Issuer, client and callback differ, and admins must sign in afresh."""
    for oktaLogin, prompt in ((loadUserLogin(), None), (loadAdminLogin(), ["login"])):
        address = client.get(f"/auth/{oktaLogin.role.value}/login").headers["location"]
        query = parse_qs(urlsplit(address).query)
        assert address.startswith(f"{oktaLogin.issuer}/v1/authorize?")
        assert query["client_id"] == [oktaLogin.clientId]
        assert query["redirect_uri"] == [oktaLogin.callbackUrl]
        assert query["code_challenge_method"] == ["S256"]
        assert query.get("prompt") == prompt


def testAdminLoginRequiresGroup(client: TestClient, okta: FakeOkta) -> None:
    """Someone outside the admin group gets 403 and no token."""
    response = signIn(client, okta, "admin", accessGroups=["Everyone"])
    assert response.status_code == 403
    assert "access_token" not in response.json()


def testAdminLoginMustBeRecent(client: TestClient, okta: FakeOkta) -> None:
    """An old Okta session isn't enough for administrators, but is for users."""
    anHourAgo = int(time.time()) - 3600
    assert signIn(client, okta, "admin", auth_time=anHourAgo).status_code == 400
    assert signIn(client, okta, "user", auth_time=anHourAgo).status_code == 200


def testUserLoginCannotFinishOnAdminCallback(client: TestClient, okta: FakeOkta) -> None:
    """A code from the user login is useless at the admin callback."""
    parameters = okta.approveLogin(client.get("/auth/user/login").headers["location"])
    client.cookies.set("blog_admin_login", parameters["state"])
    assert client.get("/auth/admin/callback", params=parameters).status_code == 400


def testCallbackWorksOnce(client: TestClient, okta: FakeOkta) -> None:
    """Replaying a callback fails."""
    parameters = okta.approveLogin(client.get("/auth/user/login").headers["location"])
    assert client.get("/auth/user/callback", params=parameters).status_code == 200
    client.cookies.set("blog_user_login", parameters["state"])
    assert client.get("/auth/user/callback", params=parameters).status_code == 400


def testCallbackNeedsSameBrowser(client: TestClient, okta: FakeOkta) -> None:
    """A callback link opened in another browser fails."""
    parameters = okta.approveLogin(client.get("/auth/user/login").headers["location"])
    client.cookies.clear()
    assert client.get("/auth/user/callback", params=parameters).status_code == 400


@pytest.mark.parametrize(
    "changes", [{"nonce": "other"}, {"aud": "admin-client"}, {"exp": 1}, {"sub": "someone-else"}]
)
def testInvalidIdTokensAreRejected(client: TestClient, okta: FakeOkta, changes: dict) -> None:
    """The ID token must match this sign-in and this person."""
    parameters = okta.approveLogin(client.get("/auth/user/login").headers["location"], **changes)
    response = client.get("/auth/user/callback", params=parameters)
    assert response.status_code == 400
    assert "access_token" not in response.json()


def testRefusedLoginIsExplained(client: TestClient) -> None:
    """Okta's error leads to a readable answer, not a crash."""
    location = client.get("/auth/user/login").headers["location"]
    state = parse_qs(urlsplit(location).query)["state"][0]
    response = client.get("/auth/user/callback", params={"state": state, "error": "access_denied"})
    assert response.status_code == 400
    assert "Okta didn't complete the sign-in" in response.json()["detail"]


def testClientsMustDiffer() -> None:
    """The app refuses to start when both logins share a client."""
    with pytest.raises(ValueError, match="CLIENT_ID"):
        Settings(okta_user_client_id="same", okta_admin_client_id="same")


def testSharedIssuerNeedsOptIn() -> None:
    """The app refuses a shared issuer unless it is explicitly allowed."""
    shared = {"okta_user_issuer": "https://okta.test/x", "okta_admin_issuer": "https://okta.test/x/"}
    with pytest.raises(ValueError, match="OKTA_ALLOW_SHARED_ISSUER"):
        Settings(**shared)
    assert Settings(**shared, okta_allow_shared_issuer=True)


def testTokensWorkWithoutClientSecret(okta: FakeOkta) -> None:
    """A browser app has no secret. Its tokens are checked, but the built-in sign-in is off."""
    browserLogin = replace(loadUserLogin(), clientSecret="")
    person = verifyAccessToken(browserLogin, okta.createAccessToken(browserLogin))
    assert person.oktaUserId == "00u1"
    with pytest.raises(ServiceUnavailableError):
        startSignIn(browserLogin)
