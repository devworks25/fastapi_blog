"""Who may call what. These tests protect the separation of the two logins."""

import re
import time

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth.realms import loadAdminRealm, loadUserRealm
from app.main import app
from tests.fakeOkta import FakeOkta


def listOperations(prefix: str) -> list[tuple[str, str]]:
    """List the API operations under a prefix, taken from the app itself.

    Args:
        prefix: The start of the path.

    Returns:
        Method and path of each operation, with IDs filled in.
    """
    return [
        (method.upper(), re.sub(r"\{\w+\}", "1", path))
        for path, methods in app.openapi()["paths"].items()
        if path.startswith(prefix)
        for method in methods
    ]


ADMIN_OPERATIONS = listOperations("/api/v1/admin")
ADMIN_PAGES = [
    ("GET", "/admin"),
    ("GET", "/admin/posts/new"),
    ("POST", "/admin/posts"),
    ("GET", "/admin/posts/1/edit"),
    ("POST", "/admin/posts/1"),
    ("POST", "/admin/posts/1/unpublish"),
    ("POST", "/admin/posts/1/delete"),
    ("POST", "/admin/preview"),
    ("GET", "/admin/comments"),
    ("POST", "/admin/comments/1/hide"),
    ("POST", "/admin/logout"),
]


def testAdminOperationsAreFound() -> None:
    """Make sure the checks below cover the whole admin API."""
    assert len(ADMIN_OPERATIONS) == 12


@pytest.mark.parametrize(("method", "path"), ADMIN_OPERATIONS)
def testAdminApiRejectsUserToken(
    client: TestClient, userHeaders: dict[str, str], method: str, path: str
) -> None:
    """A valid blog user token gets 401 on every admin operation."""
    assert client.request(method, path, headers=userHeaders).status_code == 401


@pytest.mark.parametrize(("method", "path"), ADMIN_OPERATIONS)
def testAdminApiRejectsAnonymous(client: TestClient, method: str, path: str) -> None:
    """No token gets 401 and names the expected scheme."""
    response = client.request(method, path)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(("method", "path"), ADMIN_OPERATIONS)
def testAdminApiRequiresGroup(client: TestClient, okta: FakeOkta, method: str, path: str) -> None:
    """An admin-server token without the admin group gets 403."""
    token = okta.createAccessToken(loadAdminRealm(), groups=["Everyone"])
    assert client.request(method, path, headers={"Authorization": f"Bearer {token}"}).status_code == 403


@pytest.mark.parametrize(("method", "path"), ADMIN_PAGES)
def testAdminPagesRequireAdminLogin(client: TestClient, method: str, path: str) -> None:
    """Admin pages send people without an admin session to the admin login."""
    response = client.request(method, path)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/admin/login")


def testUserApiRejectsAdminToken(client: TestClient, adminHeaders: dict[str, str]) -> None:
    """The separation also holds in the other direction."""
    assert client.get("/api/v1/me", headers=adminHeaders).status_code == 401


def testValidTokensAreAccepted(
    client: TestClient, userHeaders: dict[str, str], adminHeaders: dict[str, str]
) -> None:
    """Each token works in its own area."""
    assert client.get("/api/v1/me", headers=userHeaders).json()["role"] == "user"
    assert client.get("/api/v1/admin/me", headers=adminHeaders).json()["role"] == "admin"


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://okta.test/oauth2/users"},
        {"aud": "api://blog-user"},
        {"cid": "user-client"},
        {"exp": 1},
        {"exp": None},
        {"cid": None},
        {"uid": None},
        {"iat": int(time.time()) + 3600},
        {"signingIssuer": "https://okta.test/oauth2/users"},
    ],
)
def testAdminApiRejectsAlteredTokens(client: TestClient, okta: FakeOkta, changes: dict) -> None:
    """Every single wrong claim is enough to reject a token that has the admin group."""
    token = okta.createAccessToken(loadAdminRealm(), **changes)
    assert client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


@pytest.mark.parametrize("groups", ["blog-admins", ["blog-admins-former"], [], None])
def testGroupMustMatchExactly(client: TestClient, okta: FakeOkta, groups: object) -> None:
    """Text, similar names and missing claims don't count as membership."""
    token = okta.createAccessToken(loadAdminRealm(), groups=groups)
    assert client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {token}"}).status_code == 403


def testOtherAlgorithmsAreRejected(client: TestClient) -> None:
    """Unsigned and shared-secret tokens never pass."""
    realm = loadAdminRealm()
    claims = {
        "iss": realm.issuer, "aud": realm.audience, "cid": realm.clientId, "uid": "x", "sub": "x",
        "iat": 1, "exp": 9999999999, "groups": ["blog-admins"],
    }
    for token in (
        jwt.encode(claims, None, algorithm="none"),
        jwt.encode(claims, "a" * 32, algorithm="HS256", headers={"kid": "key-admin"}),
        "not-a-token",
    ):
        assert client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def testUnknownKeysDoNotFloodOkta(client: TestClient, okta: FakeOkta) -> None:
    """Made-up key IDs cause at most one extra key download."""
    realm = loadUserRealm()
    token = okta.createAccessToken(realm)
    header = jwt.get_unverified_header(token)
    forged = jwt.encode({"a": 1}, okta.keys[realm.issuer], algorithm="RS256", headers={**header, "kid": "unknown"})
    for attempt in range(5):
        assert client.get("/api/v1/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401, attempt
    assert okta.keyDownloads == 1


def testOktaOutageIsReported(client: TestClient, okta: FakeOkta, userHeaders: dict[str, str]) -> None:
    """An unreachable Okta gives 503, not a false rejection."""
    okta.isReachable = False
    assert client.get("/api/v1/me", headers=userHeaders).status_code == 503
