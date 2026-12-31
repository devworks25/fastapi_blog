"""Shared test setup. Each worker uses its own database and Redis area, never the blog's."""

import os
import tempfile

WORKER = os.environ.get("PYTEST_XDIST_WORKER", "gw0")
TEST_SETTINGS = {
    "DB_NAME": f"fastapi_blog_test_{WORKER}",
    "PGVECTOR_DB": f"blog_vectors_test_{WORKER}",
    "BASE_URL": "http://testserver",
    "MEDIA_ROOT": tempfile.mkdtemp(prefix="blog-media-"),
    "BLOG_NAME": "Test Blog",
    "OKTA_ISSUER": "https://okta.test/oauth2/blog",
    "OKTA_AUDIENCE": "api://blog",
    "OKTA_CLIENT_ID": "blog-client",
    "OKTA_CLIENT_SECRET": "blog-secret",
    "OKTA_ADMIN_GROUP": "blog-admins",
    "OKTA_AGENT_GROUP": "blog-agents",
    "CHAT_ENABLED": "false",
}
os.environ.update(TEST_SETTINGS)

from collections.abc import AsyncIterator, Awaitable, Callable  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
import redis.asyncio as redis  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi import FastAPI  # noqa: E402
from httpx import AsyncClient  # noqa: E402
from sqlalchemy import Engine, NullPool, create_engine, text  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from app.auth import okta_client, service, token_check  # noqa: E402
from app.auth.okta_logins import loadAdminLogin, loadAgentLogin, loadUserLogin  # noqa: E402
from app.core.config import PROJECT_ROOT, getSettings  # noqa: E402
from app.core.database import openRedis, sessionManager  # noqa: E402
from app.main import app, lifespan  # noqa: E402
from tests.fake_okta import FakeOkta  # noqa: E402

TEST_REDIS_DATABASE = 15 - int(WORKER.removeprefix("gw"))


def buildAlembicConfig() -> Config:
    """Prepare Alembic for use inside a test.

    Returns:
        The project's Alembic configuration without its log setup.
    """
    return Config(str(PROJECT_ROOT / "alembic.ini"), attributes={"configureLogging": False})


def openEngine() -> Engine:
    """Open simple, not async, connections for preparing the test database.

    Returns:
        An engine that closes each connection after use.
    """
    return create_engine(getSettings().buildDatabaseUrl(), poolclass=NullPool)


@asynccontextmanager
async def openTestClient(testApp: FastAPI = app) -> AsyncIterator[AsyncClient]:
    """Start an application and open a browser-like client that doesn't follow redirects.

    Args:
        testApp: The application to call, by default the blog.

    Yields:
        The test client.
    """
    # A server runs lifespan itself. Tests call the application directly, so they run it here.
    async with lifespan(testApp):
        transport = httpx.ASGITransport(testApp)
        async with AsyncClient(transport=transport, base_url="http://testserver") as testClient:
            yield testClient


def recreateDatabase() -> None:
    """Drop and create the test database. The fixed name protects real data."""
    address = getSettings().buildDatabaseUrl()
    assert address.database == TEST_SETTINGS["DB_NAME"]
    server = create_engine(address.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with server.connect() as connection:
        connection.execute(text(f"DROP DATABASE IF EXISTS {TEST_SETTINGS['DB_NAME']} WITH (FORCE)"))
        connection.execute(text(f"CREATE DATABASE {TEST_SETTINGS['DB_NAME']}"))
    server.dispose()


@pytest.fixture(scope="session")
def migratedDatabase() -> None:
    """Create the test database once and run every migration."""
    recreateDatabase()
    command.upgrade(buildAlembicConfig(), "head")


@pytest.fixture
def emptyDatabase(migratedDatabase: None) -> None:
    """Give a test an empty, migrated database.

    Args:
        migratedDatabase: Makes sure the tables exist.
    """
    with openEngine().begin() as connection:
        connection.execute(
            text("TRUNCATE accounts, posts, tags, post_tags, comments RESTART IDENTITY CASCADE")
        )


@pytest.fixture
async def database(emptyDatabase: None) -> AsyncIterator[AsyncSession]:
    """Give a test a database session, for testing services without the API.

    Args:
        emptyDatabase: Empties the tables.

    Yields:
        A database session.
    """
    async with lifespan(app), sessionManager.session() as session:
        yield session


@pytest.fixture
async def okta(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[FakeOkta]:
    """Replace Okta and give sign-ins their own Redis database.

    Args:
        monkeypatch: Pytest's patching helper.

    Yields:
        The fake Okta.
    """
    fake = FakeOkta((loadUserLogin(), loadAgentLogin(), loadAdminLogin()))
    options = {**openRedis().connection_pool.connection_kwargs, "db": TEST_REDIS_DATABASE}
    testStore = redis.Redis(connection_pool=redis.ConnectionPool(**options))
    async for key in testStore.scan_iter("blog:*"):
        await testStore.delete(key)

    def openFakeClient() -> AsyncClient:
        """Open a client that talks to the fake.

        Returns:
            The fake HTTP client.
        """
        return AsyncClient(transport=httpx.MockTransport(fake.handleRequest))

    def openTestRedis() -> redis.Redis:
        """Return the separate Redis database.

        Returns:
            The test Redis client.
        """
        return testStore

    monkeypatch.setattr(okta_client, "openHttpClient", openFakeClient)
    monkeypatch.setattr(service, "openRedis", openTestRedis)
    monkeypatch.setattr(token_check, "signingKeyCache", token_check.SigningKeyCache())
    yield fake
    await testStore.aclose()


@pytest.fixture
async def client(emptyDatabase: None, okta: FakeOkta) -> AsyncIterator[AsyncClient]:
    """Give a test a client for the blog, with an empty database.

    Args:
        emptyDatabase: Empties the tables.
        okta: The fake Okta.

    Yields:
        The test client.
    """
    async with openTestClient() as testClient:
        yield testClient


@pytest.fixture
def userHeaders(okta: FakeOkta) -> dict[str, str]:
    """Build the Authorization header of a blog user.

    Args:
        okta: The fake Okta.

    Returns:
        The header.
    """
    return {"Authorization": f"Bearer {okta.createAccessToken(loadUserLogin())}"}


@pytest.fixture
def agentHeaders(okta: FakeOkta) -> dict[str, str]:
    """Build the Authorization header of an agent.

    Args:
        okta: The fake Okta.

    Returns:
        The header.
    """
    return {"Authorization": f"Bearer {okta.createAccessToken(loadAgentLogin(), 'agt1')}"}


@pytest.fixture
def adminHeaders(okta: FakeOkta) -> dict[str, str]:
    """Build the Authorization header of an administrator.

    Args:
        okta: The fake Okta.

    Returns:
        The header.
    """
    return {"Authorization": f"Bearer {okta.createAccessToken(loadAdminLogin(), 'adm1')}"}


@pytest.fixture
def createPost(client: AsyncClient, adminHeaders: dict[str, str]) -> Callable[..., Awaitable[dict]]:
    """Give a test a quick way to create posts.

    Args:
        client: The test client.
        adminHeaders: The administrator's header.

    Returns:
        A function that creates a post and returns its JSON.
    """

    async def createOne(**values: object) -> dict:
        """Create one post, published unless told otherwise.

        Args:
            **values: Fields that replace the defaults.

        Returns:
            The created post.
        """
        body = {"title": "First post", "content": "Hello **world**", "publish": True, **values}
        response = await client.post("/api/v1/admin/posts", json=body, headers=adminHeaders)
        assert response.status_code == 201, response.text
        return response.json()

    return createOne
