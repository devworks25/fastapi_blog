"""Behavior of the application as a whole."""

import json
import logging
import sys

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api.router import reportHealth
from app.core.exceptions import registerExceptionHandlers
from app.core.logging import JsonFormatter
from app.core.middleware import addMiddleware
from tests.conftest import openTestClient


@pytest.mark.parametrize("path", ["/", "/health"])
async def testHealth(client: AsyncClient, path: str) -> None:
    """The health check names each part."""
    assert (await client.get(path)).json() == {"status": "healthy", "database": "ok", "redis": "ok"}


@pytest.mark.parametrize(
    "path", ["/docs", "/redoc", "/admin", "/login", "/profile", "/about", "/static/css/blog.css"]
)
async def testThereIsNoUserInterface(client: AsyncClient, path: str) -> None:
    """Pages from earlier versions and generated documentation pages are gone."""
    response = await client.get(path)
    assert response.status_code == 404
    assert response.json() == {
        "error": {"message": "There's nothing at this address.", "code": "NOT_FOUND", "status": 404}
    }


async def testApiDescriptionStaysAvailable(client: AsyncClient) -> None:
    """Tools can still import the description of every endpoint."""
    paths = (await client.get("/openapi.json")).json()["paths"]
    assert "/api/v1/posts" in paths and "/auth/admin/login" in paths


async def testResponsesAreProtected(client: AsyncClient) -> None:
    """Answers can't be cached, framed or run as a page."""
    headers = (await client.get("/api/v1/posts")).headers
    assert headers["cache-control"] == "no-store"
    assert headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert headers["x-content-type-options"] == "nosniff"


async def testOnlyTheFrontendMayCallFromAnotherAddress() -> None:
    """Browsers allow the configured frontend and block every other website."""
    question = {"Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization"}
    application = FastAPI()
    addMiddleware(application, ["http://localhost:5173"])
    application.add_api_route("/health", reportHealth)
    async with openTestClient(application) as client:
        allowed = await client.options("/health", headers={"Origin": "http://localhost:5173", **question})
        blocked = await client.options("/health", headers={"Origin": "http://localhost:9999", **question})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in blocked.headers


async def testNoOtherAddressIsAllowedByDefault(client: AsyncClient) -> None:
    """Without ALLOWED_ORIGINS no other website can read the API in a browser."""
    response = await client.get("/api/v1/posts", headers={"Origin": "http://localhost:5173"})
    assert "access-control-allow-origin" not in response.headers


def testLogEntriesAreJson() -> None:
    """Each entry is one line that log tools can read, even with an error attached."""
    try:
        raise ValueError("broken")
    except ValueError:
        logRecord = logging.LogRecord(
            "app.test", logging.ERROR, "file", 1, "Hello %s", ("DK",), sys.exc_info()
        )
    line = JsonFormatter().format(logRecord)
    assert "\n" not in line
    logEntry = json.loads(line)
    assert (logEntry["level"], logEntry["message"]) == ("ERROR", "Hello DK")
    assert "ValueError: broken" in logEntry["error"]


async def testInvalidValuesAreNamed(client: AsyncClient) -> None:
    """A wrong value gets the same error format, with the name of the field."""
    response = await client.get("/api/v1/posts", params={"page": 0})
    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "message": "Validation failed",
            "code": "VALIDATION_ERROR",
            "status": 422,
            "details": [{"field": "query.page", "message": "Input should be greater than or equal to 1"}],
        }
    }


async def testUnexpectedErrorsHideTheirCause() -> None:
    """A programming mistake gives a plain 500 answer without any inside information."""

    async def failOnPurpose() -> None:
        """Fail like a programming mistake.

        Raises:
            ValueError: Always.
        """
        raise ValueError("a secret detail")

    application = FastAPI()
    registerExceptionHandlers(application)
    application.add_api_route("/broken", failOnPurpose)
    transport = ASGITransport(application, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        response = await client.get("/broken")
    assert response.status_code == 500
    assert response.json() == {
        "error": {"message": "Internal server error", "code": "INTERNAL_ERROR", "status": 500}
    }


async def testRequestsAreLoggedWithoutSecrets(client: AsyncClient, caplog: pytest.LogCaptureFixture) -> None:
    """The log shows the path and the result, but not the values after the question mark."""
    with caplog.at_level(logging.INFO, logger="app.core.middleware"):
        await client.get("/auth/user/callback", params={"code": "one-time-code"})
    messages = [record.getMessage() for record in caplog.records if record.name == "app.core.middleware"]
    assert len(messages) == 1
    assert messages[0].startswith("GET /auth/user/callback answered 400 in ")
