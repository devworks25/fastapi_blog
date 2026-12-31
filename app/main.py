"""Creates the FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.router import router
from app.core.config import getSettings
from app.core.database import closeRedis, sessionManager
from app.core.exceptions import registerExceptionHandlers
from app.core.logging import setUpLogging
from app.core.middleware import addMiddleware
from app.core.schemas import ErrorResponse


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
    app.include_router(router)
    return app


app = createApp()
