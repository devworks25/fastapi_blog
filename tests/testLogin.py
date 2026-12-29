"""The complete sign-in and sign-out flows for both logins."""

import re
import time
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from app.auth.realms import loadAdminRealm, loadUserRealm
from app.core.config import Settings
from tests.fakeOkta import FakeOkta


def signIn(client: TestClient, okta: FakeOkta, area: str, loginPath: str, **idChanges: object):
    """Run a whole sign-in.

    Args:
        client: The test client.
        okta: The fake Okta.
        area: "user" or "admin".
        loginPath: The address that starts the sign-in.
        **idChanges: ID token claims to replace.

    Returns:
        The callback's response.
    """
    start = client.get(loginPath)
    assert start.status_code == 303
    parameters = okta.approveLogin(start.headers["location"], **idChanges)
    return client.get(f"/auth/{area}/callback", params=parameters)


def readFormToken(page: str) -> str:
    """Find the hidden form token in a page.

    Args:
        page: The HTML.

    Returns:
        The token.
    """
    return re.search(r'name="formToken" value="([^"]+)"', page).group(1)


def testUserLoginOpensUserSessionOnly(client: TestClient, okta: FakeOkta) -> None:
    """A blog user can open their profile but not the admin area."""
    response = signIn(client, okta, "user", "/login?next=/profile")
    assert response.headers["location"] == "/profile"
    cookie = response.headers["set-cookie"]
    assert "blog_user_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    profile = client.get("/profile").text
    assert "Person 00u1" in profile and "00u1@mail.example.com" in profile
    assert client.get("/admin").headers["location"].startswith("/admin/login")


def testUserSessionIdDoesNotWorkAsAdmin(client: TestClient, okta: FakeOkta) -> None:
    """Copying a user session ID into the admin cookie gives no access."""
    signIn(client, okta, "user", "/login")
    client.cookies.set("blog_admin_session", client.cookies["blog_user_session"])
    assert client.get("/admin").status_code == 303


def testAdminLoginOpensAdminArea(client: TestClient, okta: FakeOkta) -> None:
    """The admin cookie is limited to /admin and doesn't sign in a blog user."""
    response = signIn(client, okta, "admin", "/admin/login")
    assert response.headers["location"] == "/admin"
    assert "Path=/admin;" in response.headers["set-cookie"]
    dashboard = client.get("/admin")
    assert dashboard.status_code == 200
    assert dashboard.headers["cache-control"] == "no-store"
    assert client.get("/profile").headers["location"].startswith("/login")


def testLoginsUseTheirOwnOktaConfiguration(client: TestClient) -> None:
    """Issuer, client and callback differ, and admins must sign in afresh."""
    for path, realm, prompt in (("/login", loadUserRealm(), None), ("/admin/login", loadAdminRealm(), ["login"])):
        address = client.get(path).headers["location"]
        query = parse_qs(urlsplit(address).query)
        assert address.startswith(f"{realm.issuer}/v1/authorize?")
        assert query["client_id"] == [realm.clientId]
        assert query["redirect_uri"] == [realm.callbackUrl]
        assert query["code_challenge_method"] == ["S256"]
        assert query.get("prompt") == prompt


def testAdminLoginRequiresGroup(client: TestClient, okta: FakeOkta) -> None:
    """Someone outside the admin group gets 403 and no session."""
    response = signIn(client, okta, "admin", "/admin/login", accessGroups=["Everyone"])
    assert response.status_code == 403
    assert "blog_admin_session" not in client.cookies


def testAdminLoginMustBeRecent(client: TestClient, okta: FakeOkta) -> None:
    """An old Okta session isn't enough for administrators, but is for users."""
    anHourAgo = int(time.time()) - 3600
    assert signIn(client, okta, "admin", "/admin/login", auth_time=anHourAgo).status_code == 400
    assert signIn(client, okta, "user", "/login", auth_time=anHourAgo).status_code == 303


def testUserLoginCannotFinishOnAdminCallback(client: TestClient, okta: FakeOkta) -> None:
    """A code from the user login is useless at the admin callback."""
    parameters = okta.approveLogin(client.get("/login").headers["location"])
    client.cookies.set("blog_admin_login", parameters["state"])
    assert client.get("/auth/admin/callback", params=parameters).status_code == 400


def testCallbackWorksOnce(client: TestClient, okta: FakeOkta) -> None:
    """Replaying a callback fails."""
    parameters = okta.approveLogin(client.get("/login").headers["location"])
    assert client.get("/auth/user/callback", params=parameters).status_code == 303
    client.cookies.set("blog_user_login", parameters["state"])
    assert client.get("/auth/user/callback", params=parameters).status_code == 400


def testCallbackNeedsSameBrowser(client: TestClient, okta: FakeOkta) -> None:
    """A callback link opened in another browser fails."""
    parameters = okta.approveLogin(client.get("/login").headers["location"])
    client.cookies.clear()
    assert client.get("/auth/user/callback", params=parameters).status_code == 400


@pytest.mark.parametrize("changes", [{"nonce": "other"}, {"aud": "admin-client"}, {"exp": 1}, {"sub": "someone-else"}])
def testInvalidIdTokensAreRejected(client: TestClient, okta: FakeOkta, changes: dict) -> None:
    """The ID token must match this sign-in and this person."""
    start = client.get("/login")
    parameters = okta.approveLogin(start.headers["location"], **changes)
    assert client.get("/auth/user/callback", params=parameters).status_code == 400
    assert "blog_user_session" not in client.cookies


def testRefusedLoginIsExplained(client: TestClient) -> None:
    """Okta's error leads to a readable page, not a crash."""
    state = parse_qs(urlsplit(client.get("/login").headers["location"]).query)["state"][0]
    response = client.get("/auth/user/callback", params={"state": state, "error": "access_denied"})
    assert response.status_code == 400
    assert "Sign in again" in response.text


@pytest.mark.parametrize("target", ["https://evil.test", "//evil.test", "/\\evil.test", "/\t/evil.test"])
def testLoginNeverRedirectsElsewhere(client: TestClient, okta: FakeOkta, target: str) -> None:
    """Return addresses outside the blog are ignored."""
    start = client.get("/login", params={"next": target})
    parameters = okta.approveLogin(start.headers["location"])
    assert client.get("/auth/user/callback", params=parameters).headers["location"] == "/"


@pytest.mark.parametrize(
    ("area", "loginPath", "page", "logoutPath"),
    [("user", "/login", "/profile", "/logout"), ("admin", "/admin/login", "/admin", "/admin/logout")],
)
def testLogoutEndsSession(
    client: TestClient, okta: FakeOkta, area: str, loginPath: str, page: str, logoutPath: str
) -> None:
    """Signing out needs the form token, ends the session and goes to Okta."""
    signIn(client, okta, area, loginPath)
    cookies = dict(client.cookies)
    assert client.post(logoutPath).status_code == 403
    formToken = readFormToken(client.get(page).text)
    response = client.post(logoutPath, data={"formToken": formToken})
    assert "/v1/logout?id_token_hint=" in response.headers["location"]
    for name, value in cookies.items():
        client.cookies.set(name, value)
    assert client.get(page).status_code == 303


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
