"""Database queries for accounts."""

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.model.models import Account


def findAccount(database: Session, role: str, issuer: str, oktaUserId: str) -> Account | None:
    """Find an account by its Okta user.

    Args:
        database: The database session.
        role: The login the account belongs to.
        issuer: The Okta server.
        oktaUserId: The Okta user ID.

    Returns:
        The account, or None.
    """
    query = select(Account).where(
        Account.role == role,
        Account.issuer == issuer,
        Account.okta_user_id == oktaUserId,
    )
    return database.scalar(query)


def saveAccount(
    database: Session, role: str, issuer: str, oktaUserId: str, email: str, displayName: str
) -> Account:
    """Create an account, or update it if it already exists.

    Both happen in one database command, so two requests at the same moment
    can't create the same account twice.

    Args:
        database: The database session.
        role: The login the account belongs to.
        issuer: The Okta server.
        oktaUserId: The Okta user ID.
        email: The email address.
        displayName: The name to show.

    Returns:
        The stored account.
    """
    command = insert(Account).values(
        role=role, issuer=issuer, okta_user_id=oktaUserId, email=email, display_name=displayName
    )
    command = command.on_conflict_do_update(
        constraint="uq_accounts_identity",
        set_={"email": email, "display_name": displayName, "last_seen_at": func.now()},
    )
    command = command.returning(Account)
    # populate_existing replaces the old values that SQLAlchemy may still remember.
    return database.scalars(command, execution_options={"populate_existing": True}).one()
