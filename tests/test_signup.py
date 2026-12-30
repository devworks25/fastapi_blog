"""The sign-up form: what it accepts, what reaches Okta, and what stays private."""

import logging

import httpx
import pytest
from httpx import AsyncClient
from pydantic import SecretStr

from app.auth import sign_up
from app.config import getSettings
from tests.fake_okta import FakeOkta, refuseValue

ADDRESS = "/auth/user/signup"
PASSWORD = "Blue-Kettle-42"
FORM = {
    "first_name": "Asha",
    "last_name": "Rao",
    "email": "asha@example.com",
    "password": PASSWORD,
    "confirm_password": PASSWORD,
}


async def testSignUpCreatesBlogUser(client: AsyncClient, okta: FakeOkta) -> None:
    """The person reaches Okta with the right values, and only in the group of the blog users."""
    response = await client.post(ADDRESS, json={**FORM, "first_name": " Asha "})
    assert response.status_code == 201
    assert response.json() == {
        "email": "asha@example.com",
        "sign_in_url": "http://testserver/auth/user/login",
    }
    assert okta.people == [
        {
            "profile": {
                "firstName": "Asha",
                "lastName": "Rao",
                "email": "asha@example.com",
                "login": "asha@example.com",
            },
            "credentials": {"password": {"value": PASSWORD}},
            "groupIds": ["group-of-users"],
        }
    ]


async def testEmailWorksOnlyOnce(client: AsyncClient, okta: FakeOkta) -> None:
    """A second sign-up with the same email address gets 409."""
    assert (await client.post(ADDRESS, json=FORM)).status_code == 201
    response = await client.post(ADDRESS, json=FORM)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONFLICT"
    assert len(okta.people) == 1


@pytest.mark.parametrize(
    ("changes", "fieldName"),
    [
        ({"first_name": "  "}, "body.first_name"),
        ({"last_name": "x" * 51}, "body.last_name"),
        ({"email": "asha.example.com"}, "body.email"),
        ({"email": "asha@example"}, "body.email"),
        ({"password": "short", "confirm_password": "short"}, "body.password"),
        ({"confirm_password": "Something-Else-1"}, "body.confirm_password"),
        ({"groupIds": ["admins"]}, "body.groupIds"),
    ],
)
async def testInvalidFormsAreExplained(
    client: AsyncClient, okta: FakeOkta, changes: dict, fieldName: str
) -> None:
    """Each mistake names its field, never repeats the password and never reaches Okta."""
    response = await client.post(ADDRESS, json={**FORM, **changes})
    assert response.status_code == 422
    assert [detail["field"] for detail in response.json()["error"]["details"]] == [fieldName]
    assert PASSWORD not in response.text
    assert okta.people == []


async def testPasswordRulesOfOktaAreShown(client: AsyncClient, okta: FakeOkta) -> None:
    """Okta decides which passwords are strong enough, and the person sees why."""
    okta.refusal = refuseValue("password: Password requirements were not met.")
    response = await client.post(ADDRESS, json=FORM)
    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Password requirements were not met."


async def testOtherRefusalsStayGeneral(client: AsyncClient, okta: FakeOkta) -> None:
    """Okta's other reasons are not shown word for word."""
    okta.refusal = refuseValue("login: internal detail")
    response = await client.post(ADDRESS, json=FORM)
    assert response.status_code == 422
    assert "internal detail" not in response.text


@pytest.mark.parametrize("statusCode", [401, 403, 429, 500])
async def testMissingPermissionIsNotThePersonsFault(
    client: AsyncClient, okta: FakeOkta, statusCode: int
) -> None:
    """When Okta refuses the blog itself, the answer is 503."""
    okta.refusal = httpx.Response(statusCode, json={"errorCode": "E0000006"})
    assert (await client.post(ADDRESS, json=FORM)).status_code == 503


async def testOktaOutageIsReported(client: AsyncClient, okta: FakeOkta) -> None:
    """An unreachable Okta gives 503."""
    okta.isReachable = False
    assert (await client.post(ADDRESS, json=FORM)).status_code == 503


@pytest.mark.parametrize("setting", ["okta_signup_client_id", "okta_user_group_id", "okta_issuer"])
async def testSignUpIsOffWithoutSettings(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, setting: str
) -> None:
    """While a value is missing, sign-up says that it isn't configured."""
    monkeypatch.setattr(getSettings(), setting, "")
    response = await client.post(ADDRESS, json=FORM)
    assert response.status_code == 503
    assert response.json()["error"]["message"] == "Sign-up isn't configured yet."


@pytest.mark.parametrize("privateKey", ["not-json", "{}", '{"kty": "RSA", "n": "secret-part"}'])
async def testBrokenKeyIsReported(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, privateKey: str
) -> None:
    """A key that was copied wrongly gives 503, and the log names the setting but not the key."""
    monkeypatch.setattr(getSettings(), "okta_signup_private_key", SecretStr(privateKey))
    assert (await client.post(ADDRESS, json=FORM)).status_code == 503
    assert "OKTA_SIGNUP_PRIVATE_KEY" in caplog.text
    assert "secret-part" not in caplog.text


async def testTooManySignUpsAreStopped(client: AsyncClient, okta: FakeOkta) -> None:
    """After ten tries from one address, the next one has to wait."""
    for number in range(sign_up.SIGN_UPS_PER_ADDRESS):
        form = {**FORM, "email": f"person{number}@example.com"}
        assert (await client.post(ADDRESS, json=form)).status_code == 201
    response = await client.post(ADDRESS, json={**FORM, "email": "one-more@example.com"})
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "TOO_MANY_REQUESTS"
    assert len(okta.people) == sign_up.SIGN_UPS_PER_ADDRESS


async def testAllAddressesTogetherAreLimited(
    client: AsyncClient, okta: FakeOkta, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The limit for everyone together also holds."""
    monkeypatch.setattr(sign_up, "SIGN_UPS_IN_TOTAL", 0)
    assert (await client.post(ADDRESS, json=FORM)).status_code == 429
    assert okta.people == []


async def testPasswordsAreNeverLogged(
    client: AsyncClient, okta: FakeOkta, caplog: pytest.LogCaptureFixture
) -> None:
    """No log entry contains the password, not even when Okta fails."""
    okta.refusal = httpx.Response(500)
    with caplog.at_level(logging.DEBUG):
        await client.post(ADDRESS, json=FORM)
    assert "couldn't create a person" in caplog.text
    assert PASSWORD not in caplog.text
