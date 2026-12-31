"""Limits how much of the paid AI credit people without a sign-in can use."""

import time

from app.core.config import getSettings
from app.core.database import openRedis
from app.core.exceptions import InvalidInputError, TooManyRequestsError

SECONDS_PER_HOUR = 60 * 60
SECONDS_PER_DAY = 24 * SECONDS_PER_HOUR


class VisitorLimitService:
    """Counts the questions of one visitor, and of all visitors together, in Redis."""

    def __init__(self, address: str) -> None:
        """Remember who is asking.

        Args:
            address: The visitor's network address.
        """
        self.address = address

    async def countQuestion(self, question: str) -> None:
        """Count a question, or refuse it before it costs anything.

        Args:
            question: The question.

        Raises:
            InvalidInputError: If the question is too long for a visitor.
            TooManyRequestsError: If a limit is reached.
        """
        settings = getSettings()
        if len(question) > settings.visitor_question_length:
            raise InvalidInputError(
                f"Without signing in, a question can have up to {settings.visitor_question_length} characters."
            )
        # A refused visitor must not use up the questions of the others, so this comes first.
        if await self.countUse(self.address, SECONDS_PER_HOUR) > settings.visitor_questions_per_hour:
            raise TooManyRequestsError(
                "You have reached the limit for questions without signing in. Sign in, or try again in an hour."
            )
        if await self.countUse("everyone", SECONDS_PER_DAY) > settings.visitor_questions_per_day:
            raise TooManyRequestsError(
                "Today's questions without signing in are used up. Sign in, or try again tomorrow."
            )

    async def countUse(self, name: str, seconds: int) -> int:
        """Add one to a counter that starts again every hour or day.

        Args:
            name: Whose questions are counted.
            seconds: The length of the period.

        Returns:
            The number of questions in this period, including this one.
        """
        period = int(time.time()) // seconds
        key = f"blog:visitor-questions:{name}:{seconds}:{period}"
        async with openRedis().pipeline(transaction=True) as pipeline:
            pipeline.incr(key)
            pipeline.expire(key, seconds)
            results = await pipeline.execute()
        return results[0]
