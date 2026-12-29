"""Creates the FastAPI application."""

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.router import router
from app.config import loadSettings
from app.core.logging import setUpLogging
from app.exceptions import registerErrorHandlers
from app.middleware import addMiddleware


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
    setUpLogging()
    application = FastAPI(title=settings.blog_name, version="2.0.0", docs_url=None, redoc_url=None)
    addMiddleware(application, settings.frontend_url)
    registerErrorHandlers(application)

    settings.media_root.mkdir(parents=True, exist_ok=True)
    application.mount("/media", StaticFiles(directory=settings.media_root), name="media")
    application.include_router(router)
    return application


app = createApplication()
