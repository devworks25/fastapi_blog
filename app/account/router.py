"""Endpoints that show the signed-in person's own profile."""

from fastapi import APIRouter, Depends

from app.account.models import Account
from app.account.schemas import ProfileResponse
from app.auth.dependencies import requireAdmin, requireUser
from app.core.schemas import ErrorResponse

router = APIRouter(tags=["Users"])
# main.py adds /api/v1/admin and the check for administrators.
adminRouter = APIRouter()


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


@adminRouter.get("/me", response_model=ProfileResponse)
async def readAdminProfile(account: Account = Depends(requireAdmin)) -> Account:
    """Read the administrator's own profile.

    Args:
        account: The caller.

    Returns:
        The administrator's account.
    """
    return account
