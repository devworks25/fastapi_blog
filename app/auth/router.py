"""Sign-in endpoints for all logins. They answer with JSON, not with pages."""

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse, RedirectResponse

from app.auth.dependencies import getAdminSignInService, getAgentSignInService, getUserSignInService
from app.auth.schemas import SignInResponse, SignUpFormResponse
from app.auth.service import SignInService

router = APIRouter(prefix="/auth", tags=["Sign-in"])


@router.get("/user/login", status_code=status.HTTP_303_SEE_OTHER, response_class=RedirectResponse)
async def startUserSignIn(signInService: SignInService = Depends(getUserSignInService)) -> RedirectResponse:
    """Start the blog user sign-in. Open this address in a browser. New people sign up on Okta's page.

    Args:
        signInService: Does the work.

    Returns:
        The redirect to Okta.

    Raises:
        ServiceUnavailableError: If the login isn't configured or Redis is unreachable.
    """
    return await signInService.startSignIn()


@router.post("/user/signup", response_model=SignUpFormResponse)
async def startUserSignUp(signInService: SignInService = Depends(getUserSignInService)) -> JSONResponse:
    """Start a sign-up with Okta's form in the React app. The person's details go only to Okta.

    Args:
        signInService: Does the work.

    Returns:
        The values that Okta's form needs.

    Raises:
        ServiceUnavailableError: If the login isn't configured or Redis is unreachable.
    """
    return await signInService.startSignUpForm()


@router.get("/agent/login", status_code=status.HTTP_303_SEE_OTHER, response_class=RedirectResponse)
async def startAgentSignIn(signInService: SignInService = Depends(getAgentSignInService)) -> RedirectResponse:
    """Start the agent sign-in. Open this address in a browser.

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
    interaction_code: str = "",
    state: str = "",
    error: str = "",
    signInService: SignInService = Depends(getUserSignInService),
) -> JSONResponse:
    """Finish the blog user sign-in. Okta calls this address.

    Args:
        request: The callback request.
        code: Okta's one-time code.
        interaction_code: The one-time code of Okta's form in the React app, instead of code.
        state: The state value from the callback.
        error: Okta's error code, if any.
        signInService: Does the work.

    Returns:
        An access token for the blog user endpoints.

    Raises:
        LoginFailedError: If the sign-in can't be verified.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    return await signInService.finishSignIn(request, code, state, error, interaction_code)


@router.get("/agent/callback", response_model=SignInResponse)
async def finishAgentSignIn(
    request: Request,
    code: str = "",
    state: str = "",
    error: str = "",
    signInService: SignInService = Depends(getAgentSignInService),
) -> JSONResponse:
    """Finish the agent sign-in. Okta calls this address.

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
        NotAllowedError: If the agent group is missing.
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
