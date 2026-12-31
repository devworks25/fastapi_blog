# Working in genai_blog

Read this before you change the backend, whether you are a developer or an AI assistant. The [README](README.md) shows how to start the project, and the [coding standards](doc/coding-standards.md) have every rule in detail.

## What this project does

The blog's API, built with FastAPI, PostgreSQL and Redis. It is the only project that touches the database, and it decides who may do what.

| Project | Job | How it reaches the blog |
|---|---|---|
| `genai_blog` (here) | API, database, Okta logins, answers from policies and posts (RAG) | Directly |
| `genai_blog_mcp` | MCP tools and the AI agents of the chat | Only through this API |
| `genai_blog_ui` | React website | Through this API, and the agents for the chat |

AI agents don't belong here. Their code is only in `genai_blog_mcp`.

## Where things are

A request passes through these folders in `app/`, in this order:

| Folder | Holds |
|---|---|
| `api/v1/` | Endpoints. Short: read the request, call one service, return its answer |
| `services/` | The rules of the blog, one class per subject |
| `repositories/` | Database queries, one class per table |
| `models/` | Database tables |

Around them are `schemas/` (JSON formats), `auth/` and `core/` (Okta logins and token checks), `dependencies.py` (who is calling, and the services) and `exceptions.py` (errors). `migrations/` changes the tables.

## Run and test

```bash
docker compose up -d --build                          # start, or apply a changed .env
docker compose exec fastapi alembic upgrade head      # create or upgrade the tables
docker compose logs -f fastapi                        # read the log
docker compose run --rm --build tests                 # run all tests
```

- Changes in `app/` reload the running API at once. A new package in `pyproject.toml` needs a new build.
- [Back up the database](doc/setup-guide.md#upgrade-a-blog-with-existing-posts) before you upgrade tables that hold posts.
- The tests use their own databases and a stand-in for Okta. They need PostgreSQL and Redis, which Docker Compose starts for them.

## Common tasks

### Add an endpoint

1. Describe the input and the answer in `app/schemas/`.
2. Put the rule into a service, and a new query into a repository. Neither commits: the session saves everything when the request succeeds.
3. Add the endpoint to the fitting file in `app/api/v1/`. A new file also needs a line in `app/api/v1/router.py`. A new service needs a `get...Service` function in `app/dependencies.py`.
4. Choose who may call it:

   | Dependency | Who gets in |
   |---|---|
   | none | Everyone |
   | `findUser` | Everyone. Tells who it is if they are signed in |
   | `requireUser` | Blog users and agents |
   | `requireAdmin` | Post moderators. `admin.py` already uses it for all its endpoints |
   | `requireAccount` | Everyone who is signed in, with any login |

5. Raise errors from `app/exceptions.py`, never `HTTPException` in a service.
6. Add a test in `tests/`. The fixtures `client`, `userHeaders`, `agentHeaders`, `adminHeaders` and `createPost` are in `tests/conftest.py`.

`comments.py` in `api/v1`, `services` and `schemas` (there `comment_service.py` and `comment.py`) is a good small example.

### Change a table

Change `app/models/`, then create the migration and read it before you run it:

```bash
docker compose exec fastapi alembic revision --autogenerate -m "what changed"
```

Update `doc/database/database-schema.mmd` too. A test fails when models and migrations differ.

### Add a setting

1. Add a field to `Settings` in `app/config.py`, without a default if the blog can't work without it.
2. Add it to `.env`, and with a comment to `.env.example`, which the tests read.
3. Pass it on under `environment` of the `fastapi` service in `docker-compose.yml`, as `${NAME:?}` if it is required.
4. Explain it in the [setup guide](doc/setup-guide.md#3-environment-variables).

### Change what the assistant knows

Policies are files in `app/data`. Restart the app after changing them. Published posts are added and removed by themselves, before the next answer. See the [chat assistant guide](doc/chat-assistant.md).

## Settings

All are in `.env`, and [.env.example](.env.example) explains each one. Never commit `.env`.

| Subject | Names |
|---|---|
| Names and addresses | `APP_NAME`, `BLOG_NAME`, `BASE_URL`, `WEBSITE_URL`, `ALLOWED_ORIGINS` |
| Network | `PUBLISH_HOST`, `LISTEN_HOST`, `API_PORT`, `PGADMIN_PORT`, `DB_PORT`, `REDIS_PORT` |
| Database, Redis, pgAdmin | `POSTGRES_...`, `DB_...`, `REDIS_...`, `PGADMIN_...` |
| Okta | `OKTA_ISSUER`, `OKTA_AUDIENCE`, `OKTA_CLIENT_ID`, `OKTA_CLIENT_SECRET`, `OKTA_ADMIN_GROUP`, `OKTA_AGENT_GROUP` |
| Assistant | `CHAT_ENABLED`, `BLOG_INSTALL_TARGET`, `OPENAI_...`, `TAVILY_API_KEY`, `RAG_...` |
| Limits for visitors | `VISITOR_...`, `FORWARDED_ALLOW_IPS` |

A variable that is set in your shell wins over `.env`. If the assistant refuses a correct `OPENAI_API_KEY`, start with `env -u OPENAI_API_KEY docker compose up -d`.

A new `APP_NAME` makes Docker start with empty storage for images and Redis.

## Rules

- **No hardcoded settings.** Addresses, ports, model names and limits come from `.env`.
- **Asking is free, changing needs a login.** Questions answered from the policies and published posts need no token. Writing, editing, commenting and deleting do.
- **Only your own.** People change and delete only their own posts and comments. Post moderators approve, hide and delete.
- **New posts and comments wait for approval.** An edited post waits again. Only comments by post moderators appear at once.
- **Internal details stay internal.** Never return or show file names of the policies. Link to published posts instead.
- **camelCase functions**, never starting with an underscore, each with a full docstring. A test checks this. Files, columns, settings and JSON fields use snake_case.
- **Simple code.** Small functions, clear names, few files. No new file in the project folder unless a tool needs it there.
- **No secrets** in code, documents or commits. This repository is public.
