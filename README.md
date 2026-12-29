# FastAPI Blog

A blog built with FastAPI and PostgreSQL. Readers browse without an account, signed-in users comment, and administrators write and moderate. Users and administrators sign in through two separate Okta logins.

## Start it

You need Docker. Copy `env.example` to `.env`, fill in the passwords, then run:

```bash
docker compose up -d --build
docker compose exec fastapi alembic upgrade head
```

If you already have posts, make a backup before the second command. The [setup guide](doc/setup-guide.md) shows how.

| Address | What it is |
|---|---|
| http://localhost:8000 | The blog |
| http://localhost:8000/admin | The admin area |
| http://localhost:8000/docs | The API, with a form for every endpoint |
| http://localhost:8000/health | Whether the database and Redis work |

Reading works right away. Signing in needs Okta, which the setup guide explains step by step.

## Test it

```bash
docker compose run --rm --build tests
```

The tests use their own databases and a stand-in for Okta, so they never touch your posts or your Okta account.

## Documentation

- [Setup guide](doc/setup-guide.md): Okta, environment variables, upgrades and common problems
- [Diagrams](doc/README.md): architecture, database, UML models and flows
- [Coding standards](doc/coding-standards.md): function names, docstrings and code structure
- [Chat assistant](doc/chat-assistant.md): the optional FAQ assistant
