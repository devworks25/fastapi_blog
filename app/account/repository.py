"""Database queries for accounts."""

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.account.models import Account
from app.core.repository import BaseRepository


class AccountRepository(BaseRepository[Account]):
    """Reads and writes accounts."""

    def __init__(self, session: AsyncSession) -> None:
        """Connect the repository to a session.

        Args:
            session: The database session.
        """
        super().__init__(Account, session)

    async def getByOktaUser(self, role: str, issuer: str, oktaUserId: str) -> Account | None:
        """Find an account by its Okta user.

        Args:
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
        return await self.session.scalar(query)

    async def createOrUpdate(
        self, role: str, issuer: str, oktaUserId: str, email: str, displayName: str
    ) -> Account:
        """Create an account, or update it if it already exists.

        Both happen in one database command, so two requests at the same moment
        can't create the same account twice.

        Args:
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
        accounts = await self.session.scalars(command, execution_options={"populate_existing": True})
        return accounts.one()
