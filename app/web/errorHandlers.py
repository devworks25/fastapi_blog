"""Turns errors into JSON for the API and into readable pages for browsers."""

import logging
from urllib.parse import urlencode

from fastapi import FastAPI, Request, Response, status
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.exc import OperationalError, ProgrammingError
from starlette.exceptions import HTTPException

from ..auth.dependencies import LoginRequiredError
from ..core.errors import BlogError
from .rendering import renderPage

logger = logging.getLogger(__name__)
HEADINGS = {
    400: "That didn't work",
    403: "You can't open this",
    404: "Page not found",
    422: "Something in that request isn't right",
    503: "Temporarily unavailable",
}


def wantsJson(request: Request) -> bool:
    """Tell whether the caller is an API client.

    Args:
        request: The failed request.

    Returns:
        True for API and health addresses.
    """
    return request.url.path.startswith("/api/") or request.url.path == "/health"


def buildErrorResponse(request: Request, statusCode: int, message: str) -> Response:
    """Build the right kind of answer for an error.

    Args:
        request: The failed request.
        statusCode: The HTTP status.
        message: A message that is safe to show.

    Returns:
        JSON for API clients, otherwise an HTML page.
    """
    if wantsJson(request):
        headers = {"WWW-Authenticate": "Bearer"} if statusCode == status.HTTP_401_UNAUTHORIZED else None
        return JSONResponse({"detail": message}, statusCode, headers)
    heading = HEADINGS.get(statusCode, "Something went wrong")
    isAdminArea = request.url.path.startswith(("/admin", "/auth/admin"))
    retryPath = ("/admin/login" if isAdminArea else "/login") if request.url.path.startswith("/auth/") else ""
    return renderPage(request, "error.html", statusCode, heading=heading, message=message, retryPath=retryPath)


def handleBlogError(request: Request, error: BlogError) -> Response:
    """Answer an expected error with its own status and message.

    Args:
        request: The failed request.
        error: The error.

    Returns:
        The error response.
    """
    return buildErrorResponse(request, error.statusCode, str(error))


def handleLoginRequired(request: Request, error: LoginRequiredError) -> Response:
    """Send someone without a session to the login of the area they opened.

    Args:
        request: The failed request.
        error: The error, which names the login.

    Returns:
        A redirect to the login page.
    """
    query = ""
    if request.method == "GET":
        path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        query = "?" + urlencode({"next": path})
    return RedirectResponse(f"{error.realm.loginPath}{query}", status.HTTP_303_SEE_OTHER)


def handleHttpError(request: Request, error: HTTPException) -> Response:
    """Answer framework errors, such as an unknown address.

    Args:
        request: The failed request.
        error: The error.

    Returns:
        The error response.
    """
    message = "There's nothing at this address." if error.status_code == 404 else str(error.detail)
    response = buildErrorResponse(request, error.status_code, message)
    response.headers.update(error.headers or {})
    return response


async def handleInvalidRequest(request: Request, error: RequestValidationError) -> Response:
    """Answer requests with missing or malformed values.

    Args:
        request: The failed request.
        error: The validation error.

    Returns:
        Field details for API clients, otherwise an HTML page.
    """
    if wantsJson(request):
        return await request_validation_exception_handler(request, error)
    return buildErrorResponse(request, 422, "Check the address or go back and try again.")


def handleDatabaseOutage(request: Request, error: OperationalError) -> Response:
    """Answer when PostgreSQL can't be reached.

    Args:
        request: The failed request.
        error: The database error, which is logged but not shown.

    Returns:
        A 503 response.
    """
    logger.error("The database is unavailable", exc_info=error)
    return buildErrorResponse(request, 503, "The blog's database can't be reached right now. Try again shortly.")


def handleDatabaseMismatch(request: Request, error: ProgrammingError) -> Response:
    """Answer when a query fails, most likely because a migration hasn't been run.

    Args:
        request: The failed request.
        error: The database error, which is logged but not shown.

    Returns:
        A 503 response.
    """
    logger.error("A query failed. If tables are missing, run: alembic upgrade head", exc_info=error)
    message = "The blog's database isn't ready. An administrator can find out why at /health."
    return buildErrorResponse(request, 503, message)


def registerErrorHandlers(application: FastAPI) -> None:
    """Connect every handler to the application.

    Args:
        application: The FastAPI application.
    """
    application.add_exception_handler(BlogError, handleBlogError)
    application.add_exception_handler(LoginRequiredError, handleLoginRequired)
    application.add_exception_handler(HTTPException, handleHttpError)
    application.add_exception_handler(RequestValidationError, handleInvalidRequest)
    application.add_exception_handler(OperationalError, handleDatabaseOutage)
    application.add_exception_handler(ProgrammingError, handleDatabaseMismatch)
