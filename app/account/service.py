"""Rules for the accounts of people who sign in with Okta."""

from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.account.models import Account
from app.account.repository import AccountRepository
from app.auth.token_check import VerifiedPerson

LAST_SEEN_UPDATE_PAUSE = timedelta(minutes=5)


class AccountService:
    """Connects the people in Okta with the accounts of the blog."""

    def __init__(self, session: AsyncSession) -> None:
        """Create the repository that this service needs.

        Args:
            session: The database session.
        """
        self.accountRepository = AccountRepository(session)

    async def findOrCreateAccount(
        self, verifiedPerson: VerifiedPerson, name: str = "", email: str = ""
    ) -> Account:
        """Find a person's account, or create it on their first visit.

        Args:
            verifiedPerson: The person from a checked token.
            name: The name from Okta. Only known during a sign-in.
            email: The email address from Okta. Only known during a sign-in.

        Returns:
            The stored account.
        """
        account = await self.accountRepository.getByOktaUser(
            verifiedPerson.role.value, verifiedPerson.issuer, verifiedPerson.oktaUserId
        )

        if account is not None:
            # Don't write to the database on every request, only every few minutes.
            wasSeenRecently = datetime.now(UTC) - account.last_seen_at < LAST_SEEN_UPDATE_PAUSE
            hasNewDetails = name != "" or email != ""
            if wasSeenRecently and not hasNewDetails:
                return account
            # Keep what we already know when Okta sends nothing new.
            email = email or account.email
            name = name or account.display_name
        else:
            email = email or verifiedPerson.username
            name = name or email.split("@")[0]

        return await self.accountRepository.createOrUpdate(
            role=verifiedPerson.role.value,
            issuer=verifiedPerson.issuer,
            oktaUserId=verifiedPerson.oktaUserId,
            email=email[:320],
            displayName=name[:200],
        )
