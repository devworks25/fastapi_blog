"""Creates the FastAPI application."""

from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.auth.access import DatabaseSession
from app.config import loadSettings
from app.database import checkDatabase, checkRedis
from app.errors import registerErrorHandlers
from app.routes import adminRoutes, authRoutes, blogRoutes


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


def reportHealth(database: DatabaseSession) -> JSONResponse:
    """Report whether the database and Redis work.

    Args:
        database: The database session.

    Returns:
        Status 200 when everything works, otherwise 503.
    """
    databaseStatus = checkDatabase(database)
    redisStatus = checkRedis()
    isHealthy = databaseStatus == "ok" and redisStatus == "ok"
    healthReport = {
        "status": "healthy" if isHealthy else "unhealthy",
        "database": databaseStatus,
        "redis": redisStatus,
    }
    return JSONResponse(healthReport, status_code=200 if isHealthy else 503)


def createApplication() -> FastAPI:
    """Put the application together.

    FastAPI's own documentation pages are switched off, because this project
    has no user interface. Tools can read the API description at /openapi.json.

    Returns:
        The ready application.

    Raises:
        pydantic.ValidationError: If the settings are invalid.
        OSError: If the media folder can't be created.
    """
    settings = loadSettings()
    application = FastAPI(title=settings.blog_name, version="2.0.0", docs_url=None, redoc_url=None)

    application.middleware("http")(addSecurityHeaders)
    if settings.frontend_url != "":
        allowFrontend(application, settings.frontend_url)
    registerErrorHandlers(application)

    settings.media_root.mkdir(parents=True, exist_ok=True)
    application.mount("/media", StaticFiles(directory=settings.media_root), name="media")

    application.add_api_route("/", reportHealth, include_in_schema=False)
    application.add_api_route("/health", reportHealth, tags=["Health"])
    application.include_router(blogRoutes.router)
    application.include_router(adminRoutes.router)
    application.include_router(authRoutes.router)
    if settings.chat_enabled:
        # Imported here because the chat packages are only installed when needed.
        from app.routes import chatRoutes

        application.include_router(chatRoutes.router)
    return application


app = createApplication()
