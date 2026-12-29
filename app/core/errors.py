"""Errors that the application raises on purpose, each tied to an HTTP status."""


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
    """The caller has no valid session or token for this part of the blog."""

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
