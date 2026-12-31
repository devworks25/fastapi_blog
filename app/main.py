"""Creates the FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.account import router as account
from app.auth import router as auth
from app.auth.dependencies import requireAdmin
from app.comment import admin_router as adminComments
from app.comment import router as comments
from app.core.config import getSettings
from app.core.database import DatabaseSession, checkDatabase, checkRedis, closeRedis, sessionManager
from app.core.exceptions import registerExceptionHandlers
from app.core.logging import setUpLogging
from app.core.middleware import addMiddleware
from app.core.schemas import ErrorResponse
from app.image import router as images
from app.post import admin_router as adminPosts
from app.post import my_router as myPosts
from app.post import router as posts

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open the connections when the application starts and close them when it stops.

    Args:
        app: The FastAPI application.

    Yields:
        Nothing. The application runs in the meantime.
    """
    sessionManager.open(getSettings())
    yield
    await sessionManager.close()
    await closeRedis()


async def reportHealth(database: DatabaseSession) -> JSONResponse:
    """Report whether the database and Redis work.

    Args:
        database: The database session.

    Returns:
        Status 200 when everything works, otherwise 503.
    """
    databaseStatus = await checkDatabase(database)
    redisStatus = await checkRedis()
    isHealthy = databaseStatus == "ok" and redisStatus == "ok"
    healthReport = {
        "status": "healthy" if isHealthy else "unhealthy",
        "database": databaseStatus,
        "redis": redisStatus,
    }
    return JSONResponse(healthReport, status_code=200 if isHealthy else 503)


def registerRouters(app: FastAPI, isChatEnabled: bool) -> None:
    """Connect the endpoints of every subject to the application.

    Args:
        app: The FastAPI application.
        isChatEnabled: Whether to add the optional chat assistant.
    """
    for subject in (posts, comments, account, images, myPosts):
        app.include_router(subject.router, prefix=API_PREFIX)

    # The check for administrators is here, once, so no endpoint below /admin can miss it.
    adminRouter = APIRouter(
        prefix="/admin",
        tags=["Administration"],
        dependencies=[Depends(requireAdmin)],
        responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}},
    )
    for subjectRouter in (account.adminRouter, adminPosts.router, images.adminRouter, adminComments.router):
        adminRouter.include_router(subjectRouter)
    app.include_router(adminRouter, prefix=API_PREFIX)

    if isChatEnabled:
        # Imported here because the chat packages are only installed when needed.
        from app.chat import router as chat

        app.include_router(chat.router, prefix=API_PREFIX)

    # The sign-in addresses start with /auth, without a version, because they are registered in Okta.
    app.include_router(auth.router)
    app.add_api_route("/", reportHealth, include_in_schema=False)
    app.add_api_route("/health", reportHealth, tags=["Health"])


def createApp() -> FastAPI:
    """Put the application together.

    FastAPI's own documentation pages are switched off, because this project
    has no user interface. Tools can read the API description at /openapi.json.

    Returns:
        The ready application.

    Raises:
        pydantic.ValidationError: If the settings are invalid.
        OSError: If the media folder can't be created.
    """
    settings = getSettings()
    setUpLogging()
    app = FastAPI(
        title=settings.blog_name,
        version="2.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        # Describes our own error format in /openapi.json instead of FastAPI's.
        responses={422: {"model": ErrorResponse}},
    )
    addMiddleware(app, settings.allowed_origins)
    registerExceptionHandlers(app)

    settings.media_root.mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=settings.media_root), name="media")
    registerRouters(app, settings.chat_enabled)
    return app


app = createApp()
