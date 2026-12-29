"""Sign-in endpoints for both logins. They answer with JSON, not with pages."""

from fastapi import APIRouter, Request, status
from fastapi.responses import JSONResponse, RedirectResponse

from app.auth.okta_logins import loadAdminLogin, loadUserLogin
from app.auth.sign_in import finishSignIn, startSignIn
from app.dependencies import DatabaseSession
from app.schemas.account import SignInResponse

router = APIRouter(prefix="/auth", tags=["Sign-in"])


@router.get("/user/login", status_code=status.HTTP_303_SEE_OTHER, response_class=RedirectResponse)
def startUserSignIn() -> RedirectResponse:
    """Start the blog user sign-in. Open this address in a browser.

    Returns:
        The redirect to Okta.

    Raises:
        ServiceUnavailableError: If the login isn't configured or Redis is unreachable.
    """
    return startSignIn(loadUserLogin())


@router.get("/admin/login", status_code=status.HTTP_303_SEE_OTHER, response_class=RedirectResponse)
def startAdminSignIn() -> RedirectResponse:
    """Start the administrator sign-in. Open this address in a browser.

    Returns:
        The redirect to Okta.

    Raises:
        ServiceUnavailableError: If the login isn't configured or Redis is unreachable.
    """
    return startSignIn(loadAdminLogin())


@router.get("/user/callback", response_model=SignInResponse)
def finishUserSignIn(
    request: Request, database: DatabaseSession, code: str = "", state: str = "", error: str = ""
) -> JSONResponse:
    """Finish the blog user sign-in. Okta calls this address.

    Args:
        request: The callback request.
        database: The database session.
        code: Okta's one-time code.
        state: The state value from the callback.
        error: Okta's error code, if any.

    Returns:
        An access token for the blog user endpoints.

    Raises:
        LoginFailedError: If the sign-in can't be verified.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    return finishSignIn(loadUserLogin(), request, database, code, state, error)


@router.get("/admin/callback", response_model=SignInResponse)
def finishAdminSignIn(
    request: Request, database: DatabaseSession, code: str = "", state: str = "", error: str = ""
) -> JSONResponse:
    """Finish the administrator sign-in. Okta calls this address.

    Args:
        request: The callback request.
        database: The database session.
        code: Okta's one-time code.
        state: The state value from the callback.
        error: Okta's error code, if any.

    Returns:
        An access token for the admin endpoints.

    Raises:
        LoginFailedError: If the sign-in can't be verified.
        NotAllowedError: If the admin group is missing.
        ServiceUnavailableError: If Redis or Okta is unreachable.
    """
    return finishSignIn(loadAdminLogin(), request, database, code, state, error)
