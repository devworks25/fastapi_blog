"""The two separate Okta configurations: one for blog users, one for administrators."""

from dataclasses import dataclass, field
from functools import lru_cache

from ..core.config import loadSettings
from ..db.models import AccountRole


@dataclass(frozen=True)
class OktaRealm:
    """Everything that belongs to one login and is never shared with the other."""

    role: AccountRole
    issuer: str
    audience: str
    clientId: str
    clientSecret: str = field(repr=False)
    callbackUrl: str
    loginPath: str
    sessionCookie: str
    sessionCookiePath: str
    requiredGroup: str | None = None
    requiresFreshLogin: bool = False

    def isConfigured(self) -> bool:
        """Tell whether the Okta settings of this login are filled in.

        Returns:
            True when the issuer, client ID and client secret are all set.
        """
        return bool(self.issuer and self.clientId and self.clientSecret)

    def endpointUrl(self, name: str) -> str:
        """Build the address of one of this authorization server's endpoints.

        Args:
            name: The endpoint, for example "authorize", "token", "keys" or "logout".

        Returns:
            The full endpoint URL.
        """
        return f"{self.issuer}/v1/{name}"


@lru_cache(maxsize=1)
def loadUserRealm() -> OktaRealm:
    """Build the login configuration for regular blog users.

    Returns:
        The blog user realm.
    """
    settings = loadSettings()
    return OktaRealm(
        role=AccountRole.user,
        issuer=settings.okta_user_issuer,
        audience=settings.okta_user_audience,
        clientId=settings.okta_user_client_id,
        clientSecret=settings.okta_user_client_secret.get_secret_value(),
        callbackUrl=f"{settings.base_url}/auth/user/callback",
        loginPath="/login",
        sessionCookie="blog_user_session",
        sessionCookiePath="/",
    )


@lru_cache(maxsize=1)
def loadAdminRealm() -> OktaRealm:
    """Build the login configuration for administrators.

    Returns:
        The administrator realm, which also requires the admin group.
    """
    settings = loadSettings()
    return OktaRealm(
        role=AccountRole.admin,
        issuer=settings.okta_admin_issuer,
        audience=settings.okta_admin_audience,
        clientId=settings.okta_admin_client_id,
        clientSecret=settings.okta_admin_client_secret.get_secret_value(),
        callbackUrl=f"{settings.base_url}/auth/admin/callback",
        loginPath="/admin/login",
        sessionCookie="blog_admin_session",
        sessionCookiePath="/admin",
        requiredGroup=settings.okta_admin_group,
        requiresFreshLogin=True,
    )
