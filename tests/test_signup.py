"""The sign-up with Okta's form in the React app."""

import pytest
from httpx import AsyncClient
from pydantic import SecretStr

from app.core.config import getSettings
from tests.fake_okta import FakeOkta

ADDRESS = "/auth/user/signup"


async def testSignUpFormSignsPersonIn(client: AsyncClient, okta: FakeOkta) -> None:
    """After the form, the person gets a token of a blog user and nothing more."""
    parameters = okta.approveSignUpForm((await client.post(ADDRESS)).json(), "new1")
    response = await client.get("/auth/user/callback", params=parameters)
    assert response.status_code == 200
    assert response.json()["role"] == "user"
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert (await client.get("/api/v1/me", headers=headers)).status_code == 200
    assert (await client.get("/api/v1/admin/me", headers=headers)).status_code == 401


async def testFormGetsNoSecrets(client: AsyncClient) -> None:
    """The browser learns neither the client secret nor the PKCE verifier."""
    response = await client.post(ADDRESS)
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["scopes"] == ["openid", "profile", "email"]
    assert set(response.json()) == {
        "issuer",
        "client_id",
        "redirect_uri",
        "scopes",
        "state",
        "nonce",
        "code_challenge",
    }
    assert getSettings().okta_client_secret.get_secret_value() not in response.text


async def testFormCodeWorksOnceAndInOneBrowser(client: AsyncClient, okta: FakeOkta) -> None:
    """Another browser can't use the code, and nobody can use it twice."""
    parameters = okta.approveSignUpForm((await client.post(ADDRESS)).json())
    cookies = dict(client.cookies)
    client.cookies.clear()
    assert (await client.get("/auth/user/callback", params=parameters)).status_code == 400
    client.cookies.update(cookies)
    assert (await client.get("/auth/user/callback", params=parameters)).status_code == 200
    client.cookies.update(cookies)
    assert (await client.get("/auth/user/callback", params=parameters)).status_code == 400


@pytest.mark.parametrize("area", ["agent", "admin"])
async def testFormCannotFinishOtherLogins(client: AsyncClient, okta: FakeOkta, area: str) -> None:
    """The form is only for blog users, so the other callbacks don't accept its code."""
    parameters = okta.approveSignUpForm((await client.post(ADDRESS)).json())
    client.cookies.set(f"blog_{area}_login", parameters["state"])
    assert (await client.get(f"/auth/{area}/callback", params=parameters)).status_code == 400


async def testSignUpNeedsConfiguredLogin(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without the client secret, the form can't start."""
    monkeypatch.setattr(getSettings(), "okta_client_secret", SecretStr(""))
    assert (await client.post(ADDRESS)).status_code == 503
