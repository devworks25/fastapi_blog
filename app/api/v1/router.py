"""Collects the endpoints of version 1 of the API."""

from fastapi import APIRouter

from app.api.v1 import admin, comments, posts, users
from app.config import loadSettings

router = APIRouter(prefix="/api/v1")
router.include_router(posts.router)
router.include_router(comments.router)
router.include_router(users.router)
router.include_router(admin.router)

if loadSettings().chat_enabled:
    # Imported here because the chat packages are only installed when needed.
    from app.api.v1 import chat

    router.include_router(chat.router)
