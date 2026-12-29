"""Code that runs before and after every request."""

import logging
import time

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

logger = logging.getLogger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """Writes one log entry for every request."""

    async def dispatch(self, request: Request, callNext: RequestResponseEndpoint) -> Response:
        """Measure how long a request takes and log the result.

        Only the path is logged. The part after "?" can hold one-time sign-in codes.

        Args:
            request: The request.
            callNext: Runs the rest of the application.

        Returns:
            The unchanged response.
        """
        startTime = time.perf_counter()
        response = await callNext(request)
        milliseconds = (time.perf_counter() - startTime) * 1000
        logger.info(
            "%s %s answered %d in %.0f ms",
            request.method,
            request.url.path,
            response.status_code,
            milliseconds,
        )
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Adds protective headers to every response."""

    async def dispatch(self, request: Request, callNext: RequestResponseEndpoint) -> Response:
        """Add the headers to one response.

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


def addMiddleware(app: FastAPI, allowedOrigins: list[str]) -> None:
    """Connect the middleware to the application. The one added last runs first.

    Args:
        app: The FastAPI application.
        allowedOrigins: Websites that may call the API from a browser.
    """
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowedOrigins,
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(RequestLoggingMiddleware)
