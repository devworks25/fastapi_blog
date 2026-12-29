"""The expected errors of the blog, and how they become JSON answers."""

import logging

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, ProgrammingError
from starlette.exceptions import HTTPException

logger = logging.getLogger(__name__)


class BlogError(Exception):
    """Base class for expected errors. The message is safe to show to people."""

    statusCode = 500


class InvalidInputError(BlogError):
    """The request is understood but its content is not acceptable."""

    statusCode = 422


class LoginFailedError(BlogError):
    """A sign-in could not be completed and has to be started again."""

    statusCode = 400


class NotAuthenticatedError(BlogError):
    """The caller has no valid token for this part of the API."""

    statusCode = 401


class NotAllowedError(BlogError):
    """The caller is known but may not do this."""

    statusCode = 403


class NotFoundError(BlogError):
    """The requested item does not exist or is not visible to the caller."""

    statusCode = 404


class ServiceUnavailableError(BlogError):
    """A service that the blog depends on is missing, unreachable or not configured."""

    statusCode = 503


class ConflictError(BlogError):
    """The change clashes with something that already exists."""

    statusCode = 409


def buildErrorResponse(statusCode: int, message: str) -> JSONResponse:
    """Build the JSON answer for an error.

    Args:
        statusCode: The HTTP status.
        message: A message that is safe to show.

    Returns:
        The response, which names the expected scheme when a token is missing.
    """
    headers = {"WWW-Authenticate": "Bearer"} if statusCode == status.HTTP_401_UNAUTHORIZED else None
    return JSONResponse({"detail": message}, statusCode, headers)


def handleBlogError(request: Request, error: BlogError) -> Response:
    """Answer an expected error with its own status and message.

    Args:
        request: The failed request.
        error: The error.

    Returns:
        The error response.
    """
    return buildErrorResponse(error.statusCode, str(error))


def handleHttpError(request: Request, error: HTTPException) -> Response:
    """Answer framework errors, such as an unknown address.

    Args:
        request: The failed request.
        error: The error.

    Returns:
        The error response.
    """
    message = "There's nothing at this address." if error.status_code == 404 else str(error.detail)
    response = buildErrorResponse(error.status_code, message)
    response.headers.update(error.headers or {})
    return response


def handleDatabaseOutage(request: Request, error: OperationalError) -> Response:
    """Answer when PostgreSQL can't be reached.

    Args:
        request: The failed request.
        error: The database error, which is logged but not shown.

    Returns:
        A 503 response.
    """
    logger.error("The database is unavailable", exc_info=error)
    return buildErrorResponse(503, "The blog's database can't be reached right now. Try again shortly.")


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
    return buildErrorResponse(503, message)


def registerErrorHandlers(application: FastAPI) -> None:
    """Connect every handler to the application.

    Args:
        application: The FastAPI application.
    """
    application.add_exception_handler(BlogError, handleBlogError)
    application.add_exception_handler(HTTPException, handleHttpError)
    application.add_exception_handler(OperationalError, handleDatabaseOutage)
    application.add_exception_handler(ProgrammingError, handleDatabaseMismatch)
