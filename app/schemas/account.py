"""The JSON formats for accounts and sign-ins."""

from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import DatabaseResponse


class ProfileResponse(DatabaseResponse):
    """The caller's own account."""

    id: int
    role: str
    email: str
    display_name: str
    created_at: datetime


class SignInResponse(BaseModel):
    """The answer to a finished sign-in. Send the token in the Authorization header."""

    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    role: str
    display_name: str
