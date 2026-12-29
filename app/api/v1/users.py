"""Endpoints about the signed-in blog user."""

from fastapi import APIRouter, Depends

from app.dependencies import requireUser
from app.models import Account
from app.schemas.account import ProfileResponse
from app.schemas.common import ErrorResponse

router = APIRouter(tags=["Users"])


@router.get("/me", response_model=ProfileResponse, responses={401: {"model": ErrorResponse}})
async def readProfile(account: Account = Depends(requireUser)) -> Account:
    """Read the caller's own profile.

    Args:
        account: The caller.

    Returns:
        The blog user's account.

    Raises:
        NotAuthenticatedError: If the caller has no valid blog user token.
    """
    return account
