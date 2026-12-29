"""The settings of the two Okta logins: one for blog users, one for administrators.

Both logins use the same Okta application. The admin scope tells their tokens apart:
only the administrator login asks for it, and Okta only gives it to administrators.
"""

from dataclasses import dataclass, field

from app.config import getSettings
from app.models import AccountRole

BASIC_SCOPES = "openid profile email"
ADMIN_SCOPE = "blog.admin"


@dataclass(frozen=True)
class OktaLogin:
    """The Okta settings of one login."""

    role: AccountRole
    issuer: str
    audience: str
    clientId: str
    clientSecret: str = field(repr=False)
    callbackUrl: str
    scopes: str
    requiredGroup: str | None = None
    requiresFreshSignIn: bool = False

    def canCheckTokens(self) -> bool:
        """Tell whether there are enough settings to check access tokens.

        Returns:
            True when the issuer and client ID are set.
        """
        return self.issuer != "" and self.clientId != ""

    def canStartSignIn(self) -> bool:
        """Tell whether there are enough settings to sign people in.

        Returns:
            True when the client secret is set as well.
        """
        return self.canCheckTokens() and self.clientSecret != ""

    def buildEndpointUrl(self, endpointName: str) -> str:
        """Build the address of one Okta endpoint.

        Args:
            endpointName: "authorize", "token", "keys" or "userinfo".

        Returns:
            The full address.
        """
        return f"{self.issuer}/v1/{endpointName}"


def loadUserLogin() -> OktaLogin:
    """Load the settings of the blog user login.

    Returns:
        The blog user login.
    """
    settings = getSettings()
    return OktaLogin(
        role=AccountRole.user,
        issuer=settings.okta_issuer,
        audience=settings.okta_audience,
        clientId=settings.okta_client_id,
        clientSecret=settings.okta_client_secret.get_secret_value(),
        callbackUrl=f"{settings.base_url}/auth/user/callback",
        scopes=BASIC_SCOPES,
    )


def loadAdminLogin() -> OktaLogin:
    """Load the settings of the administrator login.

    Returns:
        The administrator login, which also requires the admin scope and group.
    """
    settings = getSettings()
    return OktaLogin(
        role=AccountRole.admin,
        issuer=settings.okta_issuer,
        audience=settings.okta_audience,
        clientId=settings.okta_client_id,
        clientSecret=settings.okta_client_secret.get_secret_value(),
        callbackUrl=f"{settings.base_url}/auth/admin/callback",
        scopes=f"{BASIC_SCOPES} {ADMIN_SCOPE}",
        requiredGroup=settings.okta_admin_group,
        requiresFreshSignIn=True,
    )
