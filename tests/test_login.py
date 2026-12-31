"""The complete sign-in flows for all logins, without any pages."""

import time
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.okta_logins import loadAdminLogin, loadAgentLogin, loadUserLogin
from app.auth.service import SignInService
from app.auth.token_check import verifyAccessToken
from app.core.exceptions import ServiceUnavailableError
from tests.fake_okta import FakeOkta


async def signIn(client: AsyncClient, okta: FakeOkta, area: str, **idChanges: object) -> httpx.Response:
    """Run a whole sign-in.

    Args:
        client: The test client.
        okta: The fake Okta.
        area: "user", "agent" or "admin".
        **idChanges: ID token claims to replace.

    Returns:
        The callback's response.
    """
    start = await client.get(f"/auth/{area}/login")
    assert start.status_code == 303
    return await client.get(
        f"/auth/{area}/callback", params=okta.approveLogin(start.headers["location"], **idChanges)
    )


async def testUserLoginReturnsUserToken(client: AsyncClient, okta: FakeOkta) -> None:
    """The returned token opens the user endpoints but no admin endpoint."""
    response = await signIn(client, okta, "user")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    assert (result["token_type"], result["role"], result["display_name"]) == ("Bearer", "user", "Person 00u1")
    assert 3500 < result["expires_in"] <= 3600
    headers = {"Authorization": f"Bearer {result['access_token']}"}
    assert (await client.get("/api/v1/me", headers=headers)).json()["email"] == "00u1@mail.example.com"
    assert (await client.get("/api/v1/admin/me", headers=headers)).status_code == 401


async def testAdminLoginReturnsAdminToken(client: AsyncClient, okta: FakeOkta) -> None:
    """The returned token opens the admin endpoints but no user endpoint."""
    result = (await signIn(client, okta, "admin")).json()
    assert result["role"] == "admin"
    headers = {"Authorization": f"Bearer {result['access_token']}"}
    assert (await client.get("/api/v1/admin/me", headers=headers)).status_code == 200
    assert (await client.get("/api/v1/me", headers=headers)).status_code == 401


async def testAgentLoginReturnsAgentToken(client: AsyncClient, okta: FakeOkta) -> None:
    """The returned token opens the user endpoints, but no admin endpoint."""
    result = (await signIn(client, okta, "agent")).json()
    assert result["role"] == "agent"
    headers = {"Authorization": f"Bearer {result['access_token']}"}
    assert (await client.get("/api/v1/me", headers=headers)).json()["role"] == "agent"
    assert (await client.get("/api/v1/admin/me", headers=headers)).status_code == 401


async def testSignInLeavesNoCookie(client: AsyncClient, okta: FakeOkta) -> None:
    """Cookies never give access. The one for the sign-in is protected and then removed."""
    cookie = (await client.get("/auth/user/login")).headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/auth/user" in cookie
    await signIn(client, okta, "user")
    assert dict(client.cookies) == {}
    assert (await client.get("/api/v1/me")).status_code == 401


async def testLoginsAskOktaForDifferentAccess(client: AsyncClient) -> None:
    """Only the admin login asks for the admin scope and a fresh sign-in."""
    userCase = (loadUserLogin(), "openid profile email", None)
    agentCase = (loadAgentLogin(), "openid profile email blog.agent", None)
    adminCase = (loadAdminLogin(), "openid profile email blog.admin", ["login"])
    for oktaLogin, scopes, prompt in (userCase, agentCase, adminCase):
        address = (await client.get(f"/auth/{oktaLogin.role.value}/login")).headers["location"]
        query = parse_qs(urlsplit(address).query)
        assert address.startswith(f"{oktaLogin.issuer}/v1/authorize?")
        assert query["client_id"] == [oktaLogin.clientId]
        assert query["redirect_uri"] == [oktaLogin.callbackUrl]
        assert query["scope"] == [scopes]
        assert query["code_challenge_method"] == ["S256"]
        assert query.get("prompt") == prompt


@pytest.mark.parametrize("area", ["admin", "agent"])
async def testLoginRequiresGroup(client: AsyncClient, okta: FakeOkta, area: str) -> None:
    """Someone outside the required group gets 403 and no token."""
    response = await signIn(client, okta, area, accessGroups=["Everyone"])
    assert response.status_code == 403
    assert "access_token" not in response.json()


async def testAdminLoginMustBeRecent(client: AsyncClient, okta: FakeOkta) -> None:
    """An old Okta session isn't enough for administrators, but is for users."""
    anHourAgo = int(time.time()) - 3600
    assert (await signIn(client, okta, "admin", auth_time=anHourAgo)).status_code == 400
    assert (await signIn(client, okta, "user", auth_time=anHourAgo)).status_code == 200


async def testUserLoginCannotFinishOnAdminCallback(client: AsyncClient, okta: FakeOkta) -> None:
    """A code from the user login is useless at the admin callback."""
    parameters = okta.approveLogin((await client.get("/auth/user/login")).headers["location"])
    client.cookies.set("blog_admin_login", parameters["state"])
    assert (await client.get("/auth/admin/callback", params=parameters)).status_code == 400


async def testCallbackWorksOnce(client: AsyncClient, okta: FakeOkta) -> None:
    """Replaying a callback fails."""
    parameters = okta.approveLogin((await client.get("/auth/user/login")).headers["location"])
    assert (await client.get("/auth/user/callback", params=parameters)).status_code == 200
    client.cookies.set("blog_user_login", parameters["state"])
    assert (await client.get("/auth/user/callback", params=parameters)).status_code == 400


async def testCallbackNeedsSameBrowser(client: AsyncClient, okta: FakeOkta) -> None:
    """A callback link opened in another browser fails."""
    parameters = okta.approveLogin((await client.get("/auth/user/login")).headers["location"])
    client.cookies.clear()
    assert (await client.get("/auth/user/callback", params=parameters)).status_code == 400


@pytest.mark.parametrize(
    "changes", [{"nonce": "other"}, {"aud": "other-client"}, {"exp": 1}, {"sub": "someone-else"}]
)
async def testInvalidIdTokensAreRejected(client: AsyncClient, okta: FakeOkta, changes: dict) -> None:
    """The ID token must match this sign-in and this person."""
    parameters = okta.approveLogin((await client.get("/auth/user/login")).headers["location"], **changes)
    response = await client.get("/auth/user/callback", params=parameters)
    assert response.status_code == 400
    assert "access_token" not in response.json()


async def testRefusedLoginIsExplained(client: AsyncClient) -> None:
    """Okta's error leads to a readable answer, not a crash."""
    location = (await client.get("/auth/user/login")).headers["location"]
    state = parse_qs(urlsplit(location).query)["state"][0]
    response = await client.get("/auth/user/callback", params={"state": state, "error": "access_denied"})
    assert response.status_code == 400
    assert "Okta didn't complete the sign-in" in response.json()["error"]["message"]


async def testTokensWorkWithoutClientSecret(okta: FakeOkta) -> None:
    """A browser app has no secret. Its tokens are checked, but the built-in sign-in is off."""
    browserLogin = replace(loadUserLogin(), clientSecret="")
    person = await verifyAccessToken(browserLogin, okta.createAccessToken(browserLogin))
    assert person.oktaUserId == "00u1"
    with pytest.raises(ServiceUnavailableError):
        await SignInService(browserLogin, AsyncSession()).startSignIn()
