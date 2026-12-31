"""The expected errors of the blog, and how every error becomes the same JSON format."""

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, ProgrammingError
from starlette.exceptions import HTTPException

logger = logging.getLogger(__name__)


class AppException(Exception):
    """Base class for expected errors. The message is safe to show to people."""

    statusCode = 500
    errorCode = "INTERNAL_ERROR"


class LoginFailedError(AppException):
    """A sign-in could not be completed and has to be started again."""

    statusCode = 400
    errorCode = "LOGIN_FAILED"


class NotAuthenticatedError(AppException):
    """The caller has no valid token for this part of the API."""

    statusCode = 401
    errorCode = "NOT_AUTHENTICATED"


class NotAllowedError(AppException):
    """The caller is known but may not do this."""

    statusCode = 403
    errorCode = "NOT_ALLOWED"


class NotFoundError(AppException):
    """The requested item does not exist or is not visible to the caller."""

    statusCode = 404
    errorCode = "NOT_FOUND"


class ConflictError(AppException):
    """The change clashes with something that already exists."""

    statusCode = 409
    errorCode = "CONFLICT"


class InvalidInputError(AppException):
    """The request is understood but its content is not acceptable."""

    statusCode = 422
    errorCode = "INVALID_INPUT"


class TooManyRequestsError(AppException):
    """The caller has used up what is allowed in this period."""

    statusCode = 429
    errorCode = "TOO_MANY_REQUESTS"


class ServiceUnavailableError(AppException):
    """A service that the blog depends on is missing, unreachable or not configured."""

    statusCode = 503
    errorCode = "SERVICE_UNAVAILABLE"


def buildErrorResponse(
    statusCode: int, message: str, errorCode: str, details: list[dict[str, Any]] | None = None
) -> JSONResponse:
    """Build the JSON answer for an error.

    Args:
        statusCode: The HTTP status.
        message: A message that is safe to show.
        errorCode: A fixed name for the kind of error, which a frontend can check.
        details: The invalid fields, if there are any.

    Returns:
        The response, which names the expected scheme when a token is missing.
    """
    error: dict[str, Any] = {"message": message, "code": errorCode, "status": statusCode}
    if details is not None:
        error["details"] = details
    headers = {"WWW-Authenticate": "Bearer"} if statusCode == 401 else None
    return JSONResponse({"error": error}, statusCode, headers)


async def handleAppException(request: Request, error: AppException) -> JSONResponse:
    """Answer an expected error with its own status and message.

    Args:
        request: The failed request.
        error: The error.

    Returns:
        The error response.
    """
    return buildErrorResponse(error.statusCode, str(error), error.errorCode)


async def handleHttpError(request: Request, error: HTTPException) -> JSONResponse:
    """Answer framework errors, such as an unknown address.

    Args:
        request: The failed request.
        error: The error.

    Returns:
        The error response.
    """
    message = "There's nothing at this address." if error.status_code == 404 else str(error.detail)
    # HTTPStatus knows the name of every status, for example 404 is NOT_FOUND.
    response = buildErrorResponse(error.status_code, message, HTTPStatus(error.status_code).name)
    response.headers.update(error.headers or {})
    return response


async def handleValidationError(request: Request, error: RequestValidationError) -> JSONResponse:
    """Answer a request with missing or invalid values.

    Args:
        request: The failed request.
        error: The error, which lists every invalid value.

    Returns:
        A 422 response that names each invalid field.
    """
    details = []
    for problem in error.errors():
        fieldName = ".".join(str(part) for part in problem["loc"])
        details.append({"field": fieldName, "message": problem["msg"]})
    return buildErrorResponse(422, "Validation failed", "VALIDATION_ERROR", details)


async def handleDatabaseOutage(request: Request, error: OperationalError) -> JSONResponse:
    """Answer when PostgreSQL can't be reached.

    Args:
        request: The failed request.
        error: The database error, which is logged but not shown.

    Returns:
        A 503 response.
    """
    logger.error("The database is unavailable", exc_info=error)
    message = "The blog's database can't be reached right now. Try again shortly."
    return buildErrorResponse(503, message, "SERVICE_UNAVAILABLE")


async def handleDatabaseMismatch(request: Request, error: ProgrammingError) -> JSONResponse:
    """Answer when a query fails, most likely because a migration hasn't been run.

    Args:
        request: The failed request.
        error: The database error, which is logged but not shown.

    Returns:
        A 503 response.
    """
    logger.error("A query failed. If tables are missing, run: alembic upgrade head", exc_info=error)
    message = "The blog's database isn't ready. An administrator can find out why at /health."
    return buildErrorResponse(503, message, "SERVICE_UNAVAILABLE")


async def handleUnexpectedError(request: Request, error: Exception) -> JSONResponse:
    """Answer an error that nobody expected, without showing what went wrong inside.

    Args:
        request: The failed request.
        error: The error, which is logged but not shown.

    Returns:
        A 500 response.
    """
    logger.error("%s %s failed", request.method, request.url.path, exc_info=error)
    return buildErrorResponse(500, "Internal server error", "INTERNAL_ERROR")


def registerExceptionHandlers(app: FastAPI) -> None:
    """Connect every handler to the application.

    Args:
        app: The FastAPI application.
    """
    app.add_exception_handler(AppException, handleAppException)
    app.add_exception_handler(HTTPException, handleHttpError)
    app.add_exception_handler(RequestValidationError, handleValidationError)
    app.add_exception_handler(OperationalError, handleDatabaseOutage)
    app.add_exception_handler(ProgrammingError, handleDatabaseMismatch)
    app.add_exception_handler(Exception, handleUnexpectedError)
