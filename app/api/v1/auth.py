"""Sign-in endpoints for both logins, and the sign-up. They answer with JSON, not with pages."""

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse, RedirectResponse

from app.auth.sign_in import SignInService
from app.auth.sign_up import SignUpService
from app.dependencies import (
    getAdminSignInService,
    getSignUpService,
    getUserSignInService,
)
from app.schemas.account import SignInResponse, SignUpInput, SignUpResponse
from app.schemas.common import ErrorResponse

router = APIRouter(prefix="/auth", tags=["Sign-in"])


@router.post(
    "/user/signup",
    response_model=SignUpResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
async def signUpUser(
    signUpInput: SignUpInput,
    request: Request,
    signUpService: SignUpService = Depends(getSignUpService),
) -> SignUpResponse:
    """Create a new blog user. Nobody can become an administrator here.

    Args:
        signUpInput: The five fields of the form.
        request: The request, which knows where it came from.
        signUpService: Does the work.

    Returns:
        The email address and where to sign in.

    Raises:
        ConflictError: If the email address already has an account.
        InvalidInputError: If Okta doesn't accept the password or another value.
        ServiceUnavailableError: If sign-up isn't configured, or Okta or Redis is unreachable.
        TooManyRequestsError: If there were too many sign-ups in the last hour.
    """
    networkAddress = request.client.host if request.client else "unknown"
    return await signUpService.signUp(signUpInput, networkAddress)


@router.get("/user/login", status_code=status.HTTP_303_SEE_OTHER, response_class=RedirectResponse)
async def startUserSignIn(signInService: SignInService = Depends(getUserSignInService)) -> RedirectResponse:
    """Start the blog user sign-in. Open this address in a browser.

    Args:
        signInService: Does the work.

    Returns:
        The redirect to Okta.

    Raises:
        ServiceUnavailableError: If the login isn't configured or Redis is unreachable.
    """
    return await signInService.startSignIn()


@router.get("/admin/login", status_code=status.HTTP_303_SEE_OTHER, response_class=RedirectResponse)
async def startAdminSignIn(signInService: SignInService = Depends(getAdminSignInService)) -> RedirectResponse:
    """Start the administrator sign-in. Open this address in a browser.

    Args:
        signInService: Does the work.

    Returns:
        The redirect to Okta.

    Raises:
        ServiceUnavailableError: If the login isn't configured or Redis is unreachable.
    """
    return await signInService.startSignIn()


@router.get("/user/callback", response_model=SignInResponse)
async def finishUserSignIn(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    signInService: SignInService = Depends(getUserSignInService),
) -> JSONResponse:
    """Finish the blog user sign-in. Okta calls this address.

    Args:
        request: The callback request.
        code: Okta's one-time code.
        state: The state value from the callback.
        error: Okta's error code, if any.
        signInService: Does the work.

    Returns:
        An access token for the blog user endpoints.

    Raises:
        LoginFailedError: If the sign-in can't be verified.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    return await signInService.finishSignIn(request, code, state, error)


@router.get("/admin/callback", response_model=SignInResponse)
async def finishAdminSignIn(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    signInService: SignInService = Depends(getAdminSignInService),
) -> JSONResponse:
    """Finish the administrator sign-in. Okta calls this address.

    Args:
        request: The callback request.
        code: Okta's one-time code.
        state: The state value from the callback.
        error: Okta's error code, if any.
        signInService: Does the work.

    Returns:
        An access token for the admin endpoints.

    Raises:
        LoginFailedError: If the sign-in can't be verified.
        NotAllowedError: If the admin group is missing.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    return await signInService.finishSignIn(request, code, state, error)
