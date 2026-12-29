"""The settings of the two separate Okta logins: one for blog users, one for administrators."""

from dataclasses import dataclass, field

from app.config import loadSettings
from app.model.models import AccountRole


@dataclass(frozen=True)
class OktaLogin:
    """The Okta settings of one login. The two logins never share them."""

    role: AccountRole
    issuer: str
    audience: str
    clientId: str
    clientSecret: str = field(repr=False)
    callbackUrl: str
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
    settings = loadSettings()
    return OktaLogin(
        role=AccountRole.user,
        issuer=settings.okta_user_issuer,
        audience=settings.okta_user_audience,
        clientId=settings.okta_user_client_id,
        clientSecret=settings.okta_user_client_secret.get_secret_value(),
        callbackUrl=f"{settings.base_url}/auth/user/callback",
    )


def loadAdminLogin() -> OktaLogin:
    """Load the settings of the administrator login.

    Returns:
        The administrator login, which also requires the admin group.
    """
    settings = loadSettings()
    return OktaLogin(
        role=AccountRole.admin,
        issuer=settings.okta_admin_issuer,
        audience=settings.okta_admin_audience,
        clientId=settings.okta_admin_client_id,
        clientSecret=settings.okta_admin_client_secret.get_secret_value(),
        callbackUrl=f"{settings.base_url}/auth/admin/callback",
        requiredGroup=settings.okta_admin_group,
        requiresFreshSignIn=True,
    )
