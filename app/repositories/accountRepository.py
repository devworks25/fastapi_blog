"""Database queries for accounts."""

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..db.models import Account


def findAccount(database: Session, role: str, issuer: str, oktaUserId: str) -> Account | None:
    """Find an account by its Okta identity.

    Args:
        database: The database session.
        role: The login the account belongs to.
        issuer: The Okta issuer.
        oktaUserId: The Okta user ID.

    Returns:
        The account, or None.
    """
    return database.scalar(
        select(Account).where(Account.role == role, Account.issuer == issuer, Account.okta_user_id == oktaUserId)
    )


def saveAccount(database: Session, values: dict[str, str]) -> Account:
    """Insert an account, or update its details if it already exists.

    Args:
        database: The database session.
        values: The role, issuer, okta_user_id, email and display_name.

    Returns:
        The stored account.
    """
    statement = insert(Account).values(**values)
    statement = statement.on_conflict_do_update(
        constraint="uq_accounts_identity",
        set_={
            "email": statement.excluded.email,
            "display_name": statement.excluded.display_name,
            "last_seen_at": func.now(),
        },
    ).returning(Account)
    return database.scalars(statement, execution_options={"populate_existing": True}).one()
