"""Behavior of the application as a whole."""

import json
import logging
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.router import reportHealth
from app.core.logging import JsonFormatter
from app.middleware import allowFrontend


@pytest.mark.parametrize("path", ["/", "/health"])
def testHealth(client: TestClient, path: str) -> None:
    """The health check names each part."""
    assert client.get(path).json() == {"status": "healthy", "database": "ok", "redis": "ok"}


@pytest.mark.parametrize(
    "path", ["/docs", "/redoc", "/admin", "/login", "/profile", "/about", "/static/css/blog.css"]
)
def testThereIsNoUserInterface(client: TestClient, path: str) -> None:
    """Pages from earlier versions and generated documentation pages are gone."""
    response = client.get(path)
    assert response.status_code == 404
    assert response.json() == {"detail": "There's nothing at this address."}


def testApiDescriptionStaysAvailable(client: TestClient) -> None:
    """Tools can still import the description of every endpoint."""
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/v1/posts" in paths and "/auth/admin/login" in paths


def testResponsesAreProtected(client: TestClient) -> None:
    """Answers can't be cached, framed or run as a page."""
    headers = client.get("/api/v1/posts").headers
    assert headers["cache-control"] == "no-store"
    assert headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    assert headers["x-content-type-options"] == "nosniff"


def testOnlyTheFrontendMayCallFromAnotherAddress() -> None:
    """Browsers allow the configured frontend and block every other website."""
    application = FastAPI()
    allowFrontend(application, "http://localhost:5173")
    application.add_api_route("/health", reportHealth)
    client = TestClient(application)
    question = {"Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization"}
    allowed = client.options("/health", headers={"Origin": "http://localhost:5173", **question})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    blocked = client.options("/health", headers={"Origin": "http://localhost:9999", **question})
    assert "access-control-allow-origin" not in blocked.headers


def testNoOtherAddressIsAllowedByDefault(client: TestClient) -> None:
    """Without FRONTEND_URL no other website can read the API in a browser."""
    response = client.get("/api/v1/posts", headers={"Origin": "http://localhost:5173"})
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
