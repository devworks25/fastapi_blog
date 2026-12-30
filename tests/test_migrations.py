"""Migrations on empty databases and on databases from the first version of the app."""

from collections.abc import Iterator

import pytest
from alembic import command
from sqlalchemy import text

from tests.conftest import (
    buildAlembicConfig,
    openEngine,
    openTestClient,
    recreateDatabase,
)

ORIGINAL_TABLE = """
CREATE TABLE posts (
    id SERIAL PRIMARY KEY, title VARCHAR NOT NULL, content TEXT NOT NULL,
    published BOOLEAN NOT NULL DEFAULT TRUE, author VARCHAR,
    created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now(), image VARCHAR
)"""


@pytest.fixture
def newDatabase(migratedDatabase: None) -> Iterator[None]:
    """Give a test a database without tables, and restore the normal one afterwards.

    Args:
        migratedDatabase: Makes sure the shared setup has already run.

    Yields:
        Nothing.
    """
    recreateDatabase()
    yield
    recreateDatabase()
    command.upgrade(buildAlembicConfig(), "head")


def testExistingPostsSurvive(newDatabase: None) -> None:
    """Old posts keep their ID, text, dates, author and image."""
    with openEngine().begin() as connection:
        connection.execute(text(ORIGINAL_TABLE))
        connection.execute(
            text(
                "INSERT INTO posts (title, content, published, author, created_at, updated_at, image) VALUES "
                "('Hello World', 'a', TRUE, 'Asha', '2025-01-02Z', '2025-02-03Z', 'pic.png'), "
                "('Hello, world!', 'b', FALSE, NULL, NULL, NULL, NULL), "
                "('नमस्ते', 'c', TRUE, NULL, '2025-01-05Z', NULL, NULL), "
                "('???', 'd', TRUE, NULL, '2025-01-06Z', NULL, NULL)"
            )
        )
    command.upgrade(buildAlembicConfig(), "head")
    with openEngine().connect() as connection:
        rows = connection.execute(text("SELECT * FROM posts ORDER BY id")).mappings().all()
    assert [row["slug"] for row in rows] == ["hello-world", "hello-world-2", "नमस्ते", "post-4"]
    assert [row["status"] for row in rows] == ["published", "draft", "published", "published"]
    first = rows[0]
    assert (first["id"], first["content"], first["author_name"], first["cover_image"]) == (
        1,
        "a",
        "Asha",
        "pic.png",
    )
    assert first["published_at"] == first["created_at"]
    assert (first["created_at"].year, first["updated_at"].month) == (2025, 2)
    assert rows[1]["published_at"] is None and rows[1]["created_at"] is not None

    command.downgrade(buildAlembicConfig(), "0001")
    with openEngine().connect() as connection:
        rows = connection.execute(text("SELECT * FROM posts ORDER BY id")).mappings().all()
    assert [row["published"] for row in rows] == [True, False, True, True]
    assert (rows[0]["author"], rows[0]["image"]) == ("Asha", "pic.png")


def testAgentAccountsCanBeRemovedAgain(newDatabase: None) -> None:
    """Going back to two roles deletes only the accounts of agents."""
    command.upgrade(buildAlembicConfig(), "head")
    with openEngine().begin() as connection:
        for role in ("user", "admin", "agent"):
            connection.execute(
                text(
                    "INSERT INTO accounts (issuer, okta_user_id, role, email, display_name) "
                    "VALUES ('okta', '1', :role, 'a@example.com', 'Asha')"
                ),
                {"role": role},
            )
    command.downgrade(buildAlembicConfig(), "0002")
    with openEngine().connect() as connection:
        roles = connection.execute(text("SELECT role FROM accounts ORDER BY id")).scalars().all()
    assert roles == ["user", "admin"]


def testModelsMatchMigrations(newDatabase: None) -> None:
    """A new database built by the migrations has exactly the tables the models describe."""
    command.upgrade(buildAlembicConfig(), "head")
    command.check(buildAlembicConfig())


async def testMissingTablesAreExplained(newDatabase: None) -> None:
    """Before the first migration, the API answers 503 and the health check names the command."""
    async with openTestClient() as client:
        assert (await client.get("/api/v1/posts")).status_code == 503
        health = await client.get("/health")
    assert health.status_code == 503
    assert "alembic upgrade head" in health.json()["database"]
