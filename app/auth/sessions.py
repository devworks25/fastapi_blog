"""Login attempts and sessions, kept in Redis so tokens never reach the browser."""

import hashlib
import json
import secrets
from dataclasses import asdict, dataclass, field

import redis

from ..core.connections import openRedis
from ..core.errors import ServiceUnavailableError
from ..db.models import AccountRole

LOGIN_ATTEMPT_SECONDS = 600


def createRandomValue() -> str:
    """Create an unguessable value for session IDs, states, nonces and form tokens.

    Returns:
        A URL-safe string with 256 bits of randomness.
    """
    return secrets.token_urlsafe(32)


@dataclass(frozen=True)
class TokenSet:
    """The tokens Okta returns after a successful sign-in."""

    accessToken: str = field(repr=False)
    idToken: str = field(repr=False)


@dataclass(frozen=True)
class LoginAttempt:
    """One sign-in that has started but not finished."""

    role: AccountRole
    returnPath: str
    state: str = field(default_factory=createRandomValue)
    nonce: str = field(default_factory=createRandomValue)
    codeVerifier: str = field(default_factory=createRandomValue, repr=False)


@dataclass(frozen=True)
class LoginSession:
    """One signed-in browser."""

    sessionId: str = field(repr=False)
    accessToken: str = field(repr=False)
    idToken: str = field(repr=False)
    csrfToken: str = field(repr=False)


def buildKey(kind: str, role: AccountRole, secretValue: str) -> str:
    """Build a Redis key that keeps the two logins apart and hides the secret value.

    Args:
        kind: What is stored, for example "session".
        role: The login it belongs to.
        secretValue: The session ID or state.

    Returns:
        The Redis key.
    """
    return f"blog:{kind}:{role.value}:{hashlib.sha256(secretValue.encode()).hexdigest()}"


@dataclass
class SessionStore:
    """Reads and writes login data. User and admin entries never mix."""

    def saveLoginAttempt(self, attempt: LoginAttempt) -> None:
        """Remember a started sign-in for a few minutes.

        Args:
            attempt: The sign-in to remember.

        Raises:
            ServiceUnavailableError: If Redis can't be reached.
        """
        self.writeEntry(buildKey("login", attempt.role, attempt.state), asdict(attempt), LOGIN_ATTEMPT_SECONDS)

    def consumeLoginAttempt(self, role: AccountRole, state: str) -> LoginAttempt | None:
        """Read a started sign-in and delete it, so that it works only once.

        Args:
            role: The login whose callback was called.
            state: The state value from the callback.

        Returns:
            The sign-in, or None if it is unknown, expired or already used.

        Raises:
            ServiceUnavailableError: If Redis can't be reached.
        """
        try:
            entry = openRedis().getdel(buildKey("login", role, state))
        except redis.RedisError as error:
            raise ServiceUnavailableError("Sign-in is unavailable right now. Try again shortly.") from error
        if not entry:
            return None
        values = json.loads(entry)
        return LoginAttempt(**{**values, "role": AccountRole(values["role"])})

    def createSession(self, role: AccountRole, tokens: TokenSet, lifetimeSeconds: int) -> LoginSession:
        """Store a new session that ends together with its access token.

        Args:
            role: The login that was used.
            tokens: The verified tokens.
            lifetimeSeconds: How long the session may last.

        Returns:
            The new session.

        Raises:
            ServiceUnavailableError: If Redis can't be reached.
        """
        session = LoginSession(createRandomValue(), tokens.accessToken, tokens.idToken, createRandomValue())
        values = asdict(session)
        del values["sessionId"]
        self.writeEntry(buildKey("session", role, session.sessionId), values, max(lifetimeSeconds, 1))
        return session

    def fetchSession(self, role: AccountRole, sessionId: str) -> LoginSession | None:
        """Look up a session by the ID in the browser's cookie.

        Args:
            role: The login the address belongs to.
            sessionId: The cookie value.

        Returns:
            The session, or None if it doesn't exist for this login.

        Raises:
            ServiceUnavailableError: If Redis can't be reached.
        """
        try:
            entry = openRedis().get(buildKey("session", role, sessionId))
        except redis.RedisError as error:
            raise ServiceUnavailableError("Sign-in is unavailable right now. Try again shortly.") from error
        return LoginSession(sessionId=sessionId, **json.loads(entry)) if entry else None

    def deleteSession(self, role: AccountRole, sessionId: str) -> None:
        """End a session immediately.

        Args:
            role: The login the session belongs to.
            sessionId: The session to delete.

        Raises:
            ServiceUnavailableError: If Redis can't be reached.
        """
        try:
            openRedis().delete(buildKey("session", role, sessionId))
        except redis.RedisError as error:
            raise ServiceUnavailableError("Sign-out is unavailable right now. Try again shortly.") from error

    def writeEntry(self, key: str, values: dict, lifetimeSeconds: int) -> None:
        """Write one expiring entry to Redis.

        Args:
            key: The Redis key.
            values: The values to store as JSON.
            lifetimeSeconds: When the entry disappears.

        Raises:
            ServiceUnavailableError: If Redis can't be reached.
        """
        try:
            openRedis().set(key, json.dumps(values), ex=lifetimeSeconds)
        except redis.RedisError as error:
            raise ServiceUnavailableError("Sign-in is unavailable right now. Try again shortly.") from error


sessionStore = SessionStore()
