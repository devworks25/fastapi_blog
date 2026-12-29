"""Code that runs before and after every request."""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware


async def addSecurityHeaders(
    request: Request, callNext: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Add protective headers to every response.

    Args:
        request: The request.
        callNext: Runs the rest of the application.

    Returns:
        The response with its headers.
    """
    response = await callNext(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if not request.url.path.startswith("/media"):
        response.headers["Cache-Control"] = "no-store"
    return response


def allowFrontend(application: FastAPI, frontendUrl: str) -> None:
    """Let a separate frontend, such as a React app, call the API from a browser.

    Args:
        application: The FastAPI application.
        frontendUrl: The address of the frontend.
    """
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[frontendUrl],
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )


def addMiddleware(application: FastAPI, frontendUrl: str) -> None:
    """Connect the middleware to the application.

    Args:
        application: The FastAPI application.
        frontendUrl: The address of a separate frontend, or an empty string.
    """
    application.middleware("http")(addSecurityHeaders)
    if frontendUrl != "":
        allowFrontend(application, frontendUrl)
