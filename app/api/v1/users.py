"""Endpoints about the signed-in blog user."""

from fastapi import APIRouter

from app.dependencies import SignedInUser
from app.models import Account
from app.schemas.account import ProfileResponse
from app.schemas.common import ErrorResponse

router = APIRouter(tags=["Users"])


@router.get("/me", response_model=ProfileResponse, responses={401: {"model": ErrorResponse}})
def readProfile(account: SignedInUser) -> Account:
    """Read the caller's own profile.

    Args:
        account: The caller.

    Returns:
        The blog user's account.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
    """
    return account
