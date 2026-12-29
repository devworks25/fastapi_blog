"""Shared test setup. Each worker uses its own database and Redis area, never the blog's."""

import os
import tempfile

WORKER = os.environ.get("PYTEST_XDIST_WORKER", "gw0")
TEST_SETTINGS = {
    "DB_NAME": f"fastapi_blog_test_{WORKER}",
    "BASE_URL": "http://testserver",
    "MEDIA_ROOT": tempfile.mkdtemp(prefix="blog-media-"),
    "BLOG_NAME": "Test Blog",
    "OKTA_USER_ISSUER": "https://okta.test/oauth2/users",
    "OKTA_USER_AUDIENCE": "api://blog-user",
    "OKTA_USER_CLIENT_ID": "user-client",
    "OKTA_USER_CLIENT_SECRET": "user-secret",
    "OKTA_ADMIN_ISSUER": "https://okta.test/oauth2/admins",
    "OKTA_ADMIN_AUDIENCE": "api://blog-admin",
    "OKTA_ADMIN_CLIENT_ID": "admin-client",
    "OKTA_ADMIN_CLIENT_SECRET": "admin-secret",
    "OKTA_ADMIN_GROUP": "blog-admins",
    "OKTA_ALLOW_SHARED_ISSUER": "false",
    "CHAT_ENABLED": "false",
}
os.environ.update(TEST_SETTINGS)

from collections.abc import Callable, Iterator  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402
import redis  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.auth import oktaClient, sessions, tokens  # noqa: E402
from app.auth.realms import loadAdminRealm, loadUserRealm  # noqa: E402
from app.core import connections  # noqa: E402
from app.core.config import PROJECT_ROOT, loadSettings  # noqa: E402
from app.db.database import openEngine  # noqa: E402
from app.main import app  # noqa: E402
from tests.fakeOkta import FakeOkta  # noqa: E402

TEST_REDIS_DATABASE = 15 - int(WORKER.removeprefix("gw"))


def buildAlembicConfig() -> Config:
    """Prepare Alembic for use inside a test.

    Returns:
        The project's Alembic configuration without its log setup.
    """
    return Config(str(PROJECT_ROOT / "alembic.ini"), attributes={"configureLogging": False})


def recreateDatabase() -> None:
    """Drop and create the test database. The fixed name protects real data."""
    address = loadSettings().buildDatabaseUrl()
    assert address.database == TEST_SETTINGS["DB_NAME"]
    openEngine().dispose()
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
def database(migratedDatabase: None) -> Iterator[Session]:
    """Give a test an empty, migrated database.

    Args:
        migratedDatabase: Makes sure the tables exist.

    Yields:
        A database session.
    """
    with openEngine().begin() as connection:
        connection.execute(text("TRUNCATE accounts, posts, tags, post_tags, comments RESTART IDENTITY CASCADE"))
    with Session(openEngine(), expire_on_commit=False) as session:
        yield session


@pytest.fixture
def okta(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeOkta]:
    """Replace Okta and give sessions their own Redis database.

    Args:
        monkeypatch: Pytest's patching helper.

    Yields:
        The fake Okta.
    """
    fake = FakeOkta((loadUserRealm(), loadAdminRealm()))
    client = httpx.Client(transport=httpx.MockTransport(fake.handleRequest))
    store = connections.openRedis()
    options = {**store.connection_pool.connection_kwargs, "db": TEST_REDIS_DATABASE}
    testStore = redis.Redis(connection_pool=redis.ConnectionPool(**options))
    for key in testStore.scan_iter("blog:*"):
        testStore.delete(key)

    def openFakeClient() -> httpx.Client:
        """Return the client that talks to the fake.

        Returns:
            The fake HTTP client.
        """
        return client

    def openTestRedis() -> redis.Redis:
        """Return the separate Redis database.

        Returns:
            The test Redis client.
        """
        return testStore

    monkeypatch.setattr(tokens, "openHttpClient", openFakeClient)
    monkeypatch.setattr(oktaClient, "openHttpClient", openFakeClient)
    monkeypatch.setattr(sessions, "openRedis", openTestRedis)
    monkeypatch.setattr(tokens.tokenVerifier, "keyStore", tokens.SigningKeyStore())
    yield fake
    testStore.close()


@pytest.fixture
def client(database: Session, okta: FakeOkta) -> Iterator[TestClient]:
    """Give a test a browser-like client that doesn't follow redirects.

    Args:
        database: An empty database.
        okta: The fake Okta.

    Yields:
        The test client.
    """
    with TestClient(app, follow_redirects=False) as testClient:
        yield testClient


@pytest.fixture
def userHeaders(okta: FakeOkta) -> dict[str, str]:
    """Build the Authorization header of a blog user.

    Args:
        okta: The fake Okta.

    Returns:
        The header.
    """
    return {"Authorization": f"Bearer {okta.createAccessToken(loadUserRealm())}"}


@pytest.fixture
def adminHeaders(okta: FakeOkta) -> dict[str, str]:
    """Build the Authorization header of an administrator.

    Args:
        okta: The fake Okta.

    Returns:
        The header.
    """
    return {"Authorization": f"Bearer {okta.createAccessToken(loadAdminRealm(), 'adm1')}"}


@pytest.fixture
def createPost(client: TestClient, adminHeaders: dict[str, str]) -> Callable[..., dict]:
    """Give a test a quick way to create posts.

    Args:
        client: The test client.
        adminHeaders: The administrator's header.

    Returns:
        A function that creates a post and returns its JSON.
    """

    def createOne(**values: object) -> dict:
        """Create one post, published unless told otherwise.

        Args:
            **values: Fields that replace the defaults.

        Returns:
            The created post.
        """
        body = {"title": "First post", "content": "Hello **world**", "publish": True, **values}
        response = client.post("/api/v1/admin/posts", json=body, headers=adminHeaders)
        assert response.status_code == 201, response.text
        return response.json()

    return createOne
