"""Template setup shared by every HTML page."""

from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from ..core.config import loadSettings
from ..services import textService

APP_FOLDER = Path(__file__).resolve().parents[1]
STATIC_FOLDER = APP_FOLDER / "static"
templates = Jinja2Templates(directory=APP_FOLDER / "templates")


def buildStaticUrl(path: str) -> str:
    """Build the address of a static file that changes whenever the file does.

    Args:
        path: The path inside the static folder.

    Returns:
        The address with a version, so browsers never show an old file.
    """
    return f"/static/{path}?v={int((STATIC_FOLDER / path).stat().st_mtime)}"


def buildQuery(**parameters: Any) -> str:
    """Build a query string and leave out empty values.

    Args:
        **parameters: The names and values.

    Returns:
        The query string with its question mark, or an empty string.
    """
    query = urlencode({name: value for name, value in parameters.items() if value})
    return f"?{query}" if query else ""


def formatDate(moment: datetime | None) -> str:
    """Format a date for reading.

    Args:
        moment: The date, or None.

    Returns:
        A date such as "28 Dec 2026", or an empty string.
    """
    return f"{moment.day} {moment:%b %Y}" if moment else ""


def renderPostContent(content: str) -> Markup:
    """Render sanitized Markdown so that the template doesn't escape it again.

    Args:
        content: The post content in Markdown.

    Returns:
        Safe HTML.
    """
    return Markup(textService.renderMarkdown(content))


def showsImage(path: str | None) -> bool:
    """Tell whether a stored cover image can be shown.

    Posts from the old blog may hold text that isn't an address.

    Args:
        path: The stored value.

    Returns:
        True for uploaded images and https addresses.
    """
    return bool(path) and path.startswith(("/media/", "https://"))


def renderPage(request: Request, template: str, statusCode: int = 200, **values: Any) -> HTMLResponse:
    """Render a full HTML page.

    Args:
        request: The current request.
        template: The template's path.
        statusCode: The HTTP status.
        **values: The values for the template.

    Returns:
        The HTML response.
    """
    return templates.TemplateResponse(request, template, values, status_code=statusCode)


templates.env.globals.update(
    settings=loadSettings(),
    staticUrl=buildStaticUrl,
    buildQuery=buildQuery,
    renderPostContent=renderPostContent,
    createSummary=textService.createSummary,
    readingMinutes=textService.estimateReadingMinutes,
    showsImage=showsImage,
)
templates.env.filters["formatDate"] = formatDate
