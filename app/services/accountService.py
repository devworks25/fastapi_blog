"""Rules for accounts, which are created from verified Okta identities."""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from ..db.models import Account
from ..repositories import accountRepository

if TYPE_CHECKING:
    from ..auth.tokens import Identity

LAST_SEEN_PRECISION = timedelta(minutes=5)


def recordAccount(
    database: Session, identity: "Identity", name: str | None = None, email: str | None = None
) -> Account:
    """Find or create the account of a verified person.

    Name and email are only updated when a sign-in supplies them. The last
    visit is saved at most every few minutes.

    Args:
        database: The database session.
        identity: The verified identity.
        name: The display name from Okta, during a sign-in.
        email: The email address from Okta, during a sign-in.

    Returns:
        The stored account.
    """
    account = accountRepository.findAccount(database, identity.role.value, identity.issuer, identity.oktaUserId)
    isRecent = account is not None and datetime.now(UTC) - account.last_seen_at < LAST_SEEN_PRECISION
    if isRecent and not name and not email:
        return account
    knownEmail = email or (account.email if account else identity.username)
    knownName = name or (account.display_name if account else knownEmail.split("@")[0])
    account = accountRepository.saveAccount(
        database,
        {
            "role": identity.role.value,
            "issuer": identity.issuer,
            "okta_user_id": identity.oktaUserId,
            "email": knownEmail[:320],
            "display_name": knownName[:200],
        },
    )
    database.commit()
    return account
