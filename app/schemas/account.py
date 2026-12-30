"""The JSON formats for accounts and sign-ins."""

from datetime import datetime
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    ValidationInfo,
    field_validator,
)

from app.schemas.common import DatabaseResponse

PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
# Only finds typing mistakes. Okta checks the address again.
EmailAddress = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=100, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$"),
]


class SignUpInput(BaseModel):
    """The five fields of the sign-up form."""

    model_config = ConfigDict(extra="forbid")

    first_name: PersonName
    last_name: PersonName
    email: EmailAddress
    # SecretStr keeps the password out of logs. Okta decides whether it is strong enough.
    password: SecretStr = Field(min_length=8, max_length=72)
    confirm_password: SecretStr

    @field_validator("confirm_password")
    @classmethod
    def checkPasswordsMatch(cls, confirmPassword: SecretStr, info: ValidationInfo) -> SecretStr:
        """Check that both passwords are the same.

        Args:
            confirmPassword: The repeated password.
            info: Holds the fields that were already checked.

        Returns:
            The repeated password.

        Raises:
            ValueError: If the passwords differ.
        """
        password = info.data.get("password")
        # Without a valid password, the person already gets an error about that field.
        if password is not None and confirmPassword != password:
            raise ValueError("The passwords don't match.")
        return confirmPassword


class SignUpResponse(BaseModel):
    """The answer to a finished sign-up. The person can now sign in."""

    email: str
    sign_in_url: str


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
