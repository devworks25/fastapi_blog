"""The settings of the Okta logins: one for blog users, one for agents, one for administrators.

All logins use the same Okta application. The scopes tell their tokens apart: only the
administrator login asks for the admin scope, and only the agent login for the agent scope.
Okta gives each of them only to the members of the right group.
"""

from dataclasses import dataclass, field

from app.account.models import AccountRole
from app.core.config import getSettings

BASIC_SCOPES = "openid profile email"
ADMIN_SCOPE = "blog.admin"
AGENT_SCOPE = "blog.agent"
# A token with one of these only works for the login that asks for it.
ROLE_SCOPES = {ADMIN_SCOPE, AGENT_SCOPE}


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

    def listRoleScopes(self) -> set[str]:
        """List the scopes that separate this login from the others.

        Returns:
            The admin scope, the agent scope, or nothing for blog users.
        """
        return ROLE_SCOPES.intersection(self.scopes.split())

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


def loadAgentLogin() -> OktaLogin:
    """Load the settings of the agent login.

    Returns:
        The agent login, which also requires the agent scope and group.
    """
    settings = getSettings()
    return OktaLogin(
        role=AccountRole.agent,
        issuer=settings.okta_issuer,
        audience=settings.okta_audience,
        clientId=settings.okta_client_id,
        clientSecret=settings.okta_client_secret.get_secret_value(),
        callbackUrl=f"{settings.base_url}/auth/agent/callback",
        scopes=f"{BASIC_SCOPES} {AGENT_SCOPE}",
        requiredGroup=settings.okta_agent_group,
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
