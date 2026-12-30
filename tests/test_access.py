"""Who may call what. These tests protect the separation of the logins."""

import re
import time
from collections.abc import Awaitable, Callable

import jwt
import pytest
from httpx import AsyncClient

from app.auth.okta_logins import loadAdminLogin, loadAgentLogin, loadUserLogin
from app.main import app
from tests.fake_okta import FakeOkta


def listOperations(prefix: str) -> list[tuple[str, str]]:
    """List the API operations under a prefix, taken from the app itself.

    Args:
        prefix: The start of the path.

    Returns:
        Method and path of each operation, with IDs filled in.
    """
    operations = []
    for path, methods in app.openapi()["paths"].items():
        if path.startswith(prefix):
            for method in methods:
                operations.append((method.upper(), re.sub(r"\{\w+\}", "1", path)))
    return operations


ADMIN_OPERATIONS = listOperations("/api/v1/admin")


def testAdminOperationsAreFound() -> None:
    """Make sure the checks below cover the whole admin API."""
    assert len(ADMIN_OPERATIONS) == 13


@pytest.mark.parametrize(("method", "path"), ADMIN_OPERATIONS)
async def testAdminApiRejectsUserToken(
    client: AsyncClient, userHeaders: dict[str, str], method: str, path: str
) -> None:
    """A valid blog user token gets 401 on every admin operation."""
    assert (await client.request(method, path, headers=userHeaders)).status_code == 401


@pytest.mark.parametrize(("method", "path"), ADMIN_OPERATIONS)
async def testAdminApiRejectsAnonymous(client: AsyncClient, method: str, path: str) -> None:
    """No token gets 401 and names the expected scheme."""
    response = await client.request(method, path)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(("method", "path"), ADMIN_OPERATIONS)
async def testAdminApiRequiresGroup(client: AsyncClient, okta: FakeOkta, method: str, path: str) -> None:
    """A token with the admin scope but without the admin group gets 403."""
    token = okta.createAccessToken(loadAdminLogin(), groups=["Everyone"])
    assert (
        await client.request(method, path, headers={"Authorization": f"Bearer {token}"})
    ).status_code == 403


async def testUserApiRejectsAdminToken(client: AsyncClient, adminHeaders: dict[str, str]) -> None:
    """The separation also holds in the other direction."""
    assert (await client.get("/api/v1/me", headers=adminHeaders)).status_code == 401


@pytest.mark.parametrize(("method", "path"), ADMIN_OPERATIONS)
async def testAdminApiRejectsAgentToken(
    client: AsyncClient, agentHeaders: dict[str, str], method: str, path: str
) -> None:
    """An agent may not do anything that only administrators may do."""
    assert (await client.request(method, path, headers=agentHeaders)).status_code == 401


async def testAgentHasTheAccessOfUsers(client: AsyncClient, agentHeaders: dict[str, str]) -> None:
    """An agent uses the user endpoints with an account of the role agent."""
    assert (await client.get("/api/v1/me", headers=agentHeaders)).json()["role"] == "agent"
    assert (await client.get("/api/v1/me/posts", headers=agentHeaders)).status_code == 200


async def testAgentPostsAndCommentsNeedApproval(
    client: AsyncClient, agentHeaders: dict[str, str], createPost: Callable[..., Awaitable[dict]]
) -> None:
    """What an agent writes waits for an administrator, like the texts of every user."""
    post = {"title": "By an agent", "content": "Hello"}
    response = await client.post("/api/v1/me/posts", json=post, headers=agentHeaders)
    assert response.json()["status"] == "draft"
    address = f"/api/v1/posts/{(await createPost())['slug']}/comments"
    response = await client.post(address, json={"body": "Hello"}, headers=agentHeaders)
    assert response.status_code == 201
    assert (await client.get(address)).json() == []


@pytest.mark.parametrize(
    ("changes", "statusCode"),
    [
        ({"groups": ["Everyone"]}, 403),
        ({"groups": None}, 403),
        ({"groups": ["blog-admins"]}, 403),
        ({"scp": ["blog.agent", "blog.admin"]}, 401),
        ({"scp": "blog.agent"}, 401),
    ],
)
async def testAgentNeedsScopeAndGroup(
    client: AsyncClient, okta: FakeOkta, changes: dict, statusCode: int
) -> None:
    """The agent scope without the agent group isn't enough, and nobody can have two roles at once."""
    token = okta.createAccessToken(loadAgentLogin(), **changes)
    response = await client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == statusCode


async def testAdminNeedsTheAdminLogin(client: AsyncClient, okta: FakeOkta) -> None:
    """An administrator's token from the user login doesn't open the admin area."""
    token = okta.createAccessToken(loadUserLogin(), groups=["Everyone", "blog-admins"])
    headers = {"Authorization": f"Bearer {token}"}
    assert (await client.get("/api/v1/admin/me", headers=headers)).status_code == 401
    assert (await client.get("/api/v1/me", headers=headers)).status_code == 200


async def testValidTokensAreAccepted(
    client: AsyncClient, userHeaders: dict[str, str], adminHeaders: dict[str, str]
) -> None:
    """Each token works in its own area."""
    assert (await client.get("/api/v1/me", headers=userHeaders)).json()["role"] == "user"
    assert (await client.get("/api/v1/admin/me", headers=adminHeaders)).json()["role"] == "admin"


@pytest.mark.parametrize(
    "changes",
    [
        {"iss": "https://okta.test/oauth2/other"},
        {"aud": "api://other"},
        {"cid": "other-client"},
        {"exp": 1},
        {"exp": None},
        {"cid": None},
        {"uid": None},
        {"iat": int(time.time()) + 3600},
        {"signingIssuer": "https://okta.test/oauth2/other"},
        {"scp": None},
        {"scp": ["openid", "profile", "email"]},
        {"scp": "blog.admin"},
        {"scp": ["blog.admins"]},
    ],
)
async def testAdminApiRejectsAlteredTokens(client: AsyncClient, okta: FakeOkta, changes: dict) -> None:
    """Every single wrong claim is enough to reject a token that has the admin group."""
    token = okta.createAccessToken(loadAdminLogin(), **changes)
    assert (
        await client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {token}"})
    ).status_code == 401


@pytest.mark.parametrize("groups", ["blog-admins", ["blog-admins-former"], [], None])
async def testGroupMustMatchExactly(client: AsyncClient, okta: FakeOkta, groups: object) -> None:
    """Text, similar names and missing claims don't count as membership."""
    token = okta.createAccessToken(loadAdminLogin(), groups=groups)
    assert (
        await client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {token}"})
    ).status_code == 403


async def testOtherAlgorithmsAreRejected(client: AsyncClient) -> None:
    """Unsigned and shared-secret tokens never pass."""
    oktaLogin = loadAdminLogin()
    claims = {
        "iss": oktaLogin.issuer,
        "aud": oktaLogin.audience,
        "cid": oktaLogin.clientId,
        "uid": "x",
        "sub": "x",
        "iat": 1,
        "exp": 9999999999,
        "scp": ["blog.admin"],
        "groups": ["blog-admins"],
    }
    for token in (
        jwt.encode(claims, None, algorithm="none"),
        jwt.encode(claims, "a" * 32, algorithm="HS256", headers={"kid": "blog-key"}),
        "not-a-token",
    ):
        assert (
            await client.get("/api/v1/admin/me", headers={"Authorization": f"Bearer {token}"})
        ).status_code == 401


async def testUnknownKeysDoNotFloodOkta(client: AsyncClient, okta: FakeOkta) -> None:
    """Made-up key IDs cause at most one extra key download."""
    oktaLogin = loadUserLogin()
    token = okta.createAccessToken(oktaLogin)
    header = jwt.get_unverified_header(token)
    forged = jwt.encode(
        {"a": 1}, okta.keys[oktaLogin.issuer], algorithm="RS256", headers={**header, "kid": "unknown"}
    )
    for attempt in range(5):
        assert (
            await client.get("/api/v1/me", headers={"Authorization": f"Bearer {forged}"})
        ).status_code == 401, attempt
    assert okta.keyDownloads == 1


async def testOktaOutageIsReported(client: AsyncClient, okta: FakeOkta, userHeaders: dict[str, str]) -> None:
    """An unreachable Okta gives 503, not a false rejection."""
    okta.isReachable = False
    assert (await client.get("/api/v1/me", headers=userHeaders)).status_code == 503
