"""The JSON format of an account."""

from datetime import datetime

from app.core.schemas import DatabaseResponse


class ProfileResponse(DatabaseResponse):
    """The caller's own account."""

    id: int
    role: str
    email: str
    display_name: str
    created_at: datetime
