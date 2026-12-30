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


class SignUpFormResponse(BaseModel):
    """What Okta's form in the React app needs to start a sign-up. None of it is secret."""

    issuer: str
    client_id: str
    redirect_uri: str
    scopes: list[str]
    state: str
    nonce: str
    code_challenge: str


class SignInResponse(BaseModel):
    """The answer to a finished sign-in. Send the token in the Authorization header."""

    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    role: str
    display_name: str
