"""The sign-up of new blog users."""

import redis

from app.auth.okta_users import NewPerson, OktaUserCreator
from app.config import getSettings
from app.database import openRedis
from app.exceptions import ServiceUnavailableError, TooManyRequestsError
from app.schemas.account import SignUpInput, SignUpResponse

SIGN_UP_PERIOD_SECONDS = 3600
SIGN_UPS_PER_ADDRESS = 10
SIGN_UPS_IN_TOTAL = 100


class SignUpService:
    """Creates blog users in Okta. The blog itself never stores a password."""

    def __init__(self) -> None:
        """Create the connection to Okta that a sign-up needs."""
        self.oktaUserCreator = OktaUserCreator()

    async def signUp(self, signUpInput: SignUpInput, networkAddress: str) -> SignUpResponse:
        """Create a new blog user.

        Args:
            signUpInput: The checked values of the form.
            networkAddress: The IP address that the request came from.

        Returns:
            The email address and where to sign in.

        Raises:
            ConflictError: If the email address already has an account.
            InvalidInputError: If Okta doesn't accept the password or another value.
            ServiceUnavailableError: If sign-up isn't configured, or Okta or Redis is unreachable.
            TooManyRequestsError: If there were too many sign-ups in the last hour.
        """
        if not self.oktaUserCreator.canCreatePeople():
            raise ServiceUnavailableError("Sign-up isn't configured yet.")

        await self.countSignUp(f"address:{networkAddress}", SIGN_UPS_PER_ADDRESS)
        await self.countSignUp("total", SIGN_UPS_IN_TOTAL)

        newPerson = NewPerson(
            firstName=signUpInput.first_name,
            lastName=signUpInput.last_name,
            email=signUpInput.email,
            password=signUpInput.password.get_secret_value(),
        )
        await self.oktaUserCreator.createPerson(newPerson)
        return SignUpResponse(
            email=signUpInput.email, sign_in_url=f"{getSettings().base_url}/auth/user/login"
        )

    async def countSignUp(self, counterName: str, highestCount: int) -> None:
        """Count one attempt and stop when there are too many within an hour.

        This slows down programs that create accounts or try out email addresses.

        Args:
            counterName: What is counted.
            highestCount: How many attempts are allowed per hour.

        Raises:
            ServiceUnavailableError: If Redis can't be reached.
            TooManyRequestsError: If there were too many attempts.
        """
        redisKey = f"blog:signup:{counterName}"
        try:
            # Both commands run together, so the counter always has an end time.
            async with openRedis().pipeline(transaction=True) as commands:
                commands.set(redisKey, 0, ex=SIGN_UP_PERIOD_SECONDS, nx=True)
                commands.incr(redisKey)
                results = await commands.execute()
        except redis.RedisError as error:
            raise ServiceUnavailableError("Sign-up is unavailable right now. Try again shortly.") from error
        attemptCount = results[1]
        if attemptCount > highestCount:
            raise TooManyRequestsError("Too many sign-ups. Try again in an hour.")
