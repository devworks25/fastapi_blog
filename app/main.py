"""Creates the FastAPI application."""

from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import adminRoutes as adminApi
from .api import blogRoutes as blogApi
from .auth import routes as authRoutes
from .auth.dependencies import DatabaseSession
from .core.config import loadSettings
from .services.healthService import checkHealth
from .web import adminRoutes as adminPages
from .web import blogRoutes as blogPages
from .web.errorHandlers import registerErrorHandlers
from .web.rendering import STATIC_FOLDER

DOCUMENTATION_PATHS = ("/docs", "/redoc")
PRIVATE_PATHS = ("/admin", "/auth", "/login", "/profile")


def buildContentPolicy() -> str:
    """Build the rule that tells browsers what a page may load.

    The Okta addresses are allowed as form targets because signing out is a
    form that redirects to Okta.

    Returns:
        The Content-Security-Policy value.
    """
    settings = loadSettings()
    issuers = {urlsplit(issuer) for issuer in (settings.okta_user_issuer, settings.okta_admin_issuer) if issuer}
    oktaOrigins = " ".join(sorted({f"{issuer.scheme}://{issuer.netloc}" for issuer in issuers}))
    return (
        "default-src 'self'; img-src 'self' https: data:; object-src 'none'; base-uri 'none'; "
        f"frame-ancestors 'none'; form-action 'self' {oktaOrigins}"
    ).strip()


async def addSecurityHeaders(request: Request, callNext: Callable[[Request], Awaitable[Response]]) -> Response:
    """Add protective headers to every response.

    Args:
        request: The request.
        callNext: The rest of the application.

    Returns:
        The response with its headers.
    """
    response = await callNext(request)
    path = request.url.path
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if not path.startswith(DOCUMENTATION_PATHS):
        response.headers["Content-Security-Policy"] = buildContentPolicy()
    if path.startswith(PRIVATE_PATHS):
        response.headers["Cache-Control"] = "no-store"
    elif not path.startswith(("/static", "/media")):
        response.headers.setdefault("Cache-Control", "private, no-cache")
    return response


def reportHealth(database: DatabaseSession) -> JSONResponse:
    """Report whether the blog and its services work.

    Args:
        database: The database session.

    Returns:
        Status 200 when everything works, otherwise 503 with the failing part.
    """
    report = checkHealth(database)
    isHealthy = all(state == "ok" for state in report.values())
    body = {"status": "healthy" if isHealthy else "unhealthy", **report}
    return JSONResponse(body, 200 if isHealthy else 503)


def createApplication() -> FastAPI:
    """Assemble routes, error handling and static files.

    Returns:
        The ready application.

    Raises:
        pydantic.ValidationError: If the settings are invalid.
        OSError: If the media folder can't be created.
    """
    settings = loadSettings()
    settings.media_root.mkdir(parents=True, exist_ok=True)
    application = FastAPI(title=settings.blog_name, version="2.0.0")
    application.middleware("http")(addSecurityHeaders)
    registerErrorHandlers(application)
    application.mount("/static", StaticFiles(directory=STATIC_FOLDER), name="static")
    application.mount("/media", StaticFiles(directory=settings.media_root), name="media")
    application.add_api_route("/health", reportHealth, tags=["Health"], response_class=JSONResponse)
    application.include_router(blogApi.router)
    application.include_router(adminApi.router)
    if settings.chat_enabled:
        from .chat import routes as chatRoutes

        application.include_router(chatRoutes.router)
    application.include_router(authRoutes.router)
    application.include_router(blogPages.router)
    application.include_router(adminPages.router)
    return application


app = createApplication()
