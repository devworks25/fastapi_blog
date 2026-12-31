# Coding standards

`tests/test_code_rules.py` checks the first two rules on every test run.

## Function names

Function and method names use camelCase, with no underscores or other special characters. Names say what the function does: `listPublishedPosts`, `verifyAccessToken`, `testDraftsStayPrivate`.

**This deliberately differs from [PEP 8](https://peps.python.org/pep-0008/#function-and-variable-names)**, which recommends `snake_case` for Python functions. Linters that check names, such as pep8-naming or Ruff's `N` rules, need `N802` switched off.

The rule is about functions only:

| Item | Style | Example |
|---|---|---|
| Functions and methods | camelCase | `createPost` |
| Classes | PascalCase | `OktaLogin` |
| Constants | Capitals | `MAX_UPLOAD_BYTES` |
| Local variables | camelCase | `loginAttempt` |
| Database columns, settings and API fields | snake_case | `published_at` |
| Python files | snake_case | `token_check.py` |

There is one exception, `__init__`. Python fixes this name for the method that sets up a new object, so it can't be changed. Calling a library's snake_case function is fine. If a library ever forces another exception, list it here and in the test.

## Docstrings

Every function, including nested ones, has a docstring with these parts:

- a first line that states its purpose
- `Args:` with every parameter
- `Returns:` or `Yields:`, unless it returns nothing
- `Raises:` with the errors a caller should expect

Test functions only need the first line, because their parameters are shared fixtures that are documented once.

## Easy to read

The code should be readable for someone who is new to Python:

- Class, function and variable names say what they hold or do: `verifiedPerson`, `createUnusedSlug`, `OktaLogin`. Avoid names such as `data`, `tmp` or `x`.
- One step per line. Use a normal loop instead of a long or nested one-line expression.
- Use a class when several functions share something, such as a database session. Use a plain function otherwise.
- A comment explains why something is done, not what the line does.

## Design

The code follows the guide [Production-ready FastAPI project structure](https://dev.to/datanestdigital/production-ready-fastapi-project-structure-2026-guide-b1g):

- **Endpoints are short.** They read the request, call one service and return its answer.
- **Services hold the rules.** Each one is a class, such as `PostService`, that gets the database session and creates the repositories it needs. It returns the JSON formats from the `schemas.py` of its subject.
- **Repositories hold the queries.** `BaseRepository` can find, page, count, create, update and delete the rows of any table. `PostRepository` and the others add the queries of their own table.
- **FastAPI hands out the services.** An endpoint asks for one with `Depends(getPostService)`, so a test can replace it.
- **One request, one session.** `DatabaseSessionManager` saves all changes when the request succeeds and undoes all of them after an error. Services and repositories never commit. The chat endpoint is the only exception, because an answer can take long.
- **The code is async.** Functions that wait for the database, Redis or Okta start with `async def` and are called with `await`. Slow work that isn't async, such as resizing pictures, goes through `run_in_threadpool`.

It differs from the guide on purpose in these points:

| Guide | Here | Why |
|---|---|---|
| snake_case function names | camelCase | Project rule |
| `/docs` in debug mode | Always off | There is no user interface |
| Own passwords and tokens | Two Okta logins in `app/auth` | Project rule |
| Services raise `HTTPException` | Services raise the errors in `app/core/exceptions.py` | Services then know nothing about HTTP |
| `asyncpg` | `psycopg`, also async | The app and Alembic share one driver |
| Tests use SQLite | Tests use PostgreSQL | The app uses PostgreSQL features |
| Four server processes | One | Enough for a blog, and it keeps database connections low |

## Structure

Each subject has one folder in `app`, with only the files it needs:

| File | Holds |
|---|---|
| `router.py` | Endpoints. `admin_router.py` holds those for administrators |
| `schemas.py` | JSON formats |
| `service.py` | The rules, and the function that hands out the service |
| `repository.py` | Database queries |
| `models.py` | Database tables |

| Folder | May use | Holds |
|---|---|---|
| `core` | nothing else | Settings, database, errors and other shared code |
| `account` | `auth` | The people who have signed in |
| `auth` | `account` | The Okta logins, token checks and the caller |
| `image` | `auth`, `account` | Cover images |
| `post` | `auth`, `account` | Posts and tags |
| `comment` | `auth`, `account`, `post` | Comments |
| `rag` | `post` | Reads the policies and posts, and finds the parts that answer a question |
| `chat` | `auth`, `account`, `rag` | The optional chat assistant: conversations and visitor limits |

Every folder may also use `core`. `main.py` connects the routers of all subjects. It also puts the check for administrators in front of every admin endpoint.

A new subject, such as categories, is one new folder and a line in `registerRouters` in `main.py`. If it has a table, `migrations/env.py` must import its models.

## Errors

Expected problems raise an error from `app/core/exceptions.py`, which carries the HTTP status. The handlers in the same file give every error the same format:

```json
{"error": {"message": "This post doesn't exist.", "code": "NOT_FOUND", "status": 404}}
```

`message` is for people and `code` is for programs. When values are invalid, `details` lists each `field` with its own `message`.

| Status | When |
|---|---|
| 400 | A sign-in couldn't be completed |
| 401 | The token is missing, invalid, or belongs to another login |
| 403 | The caller is known but not allowed |
| 404 | The item doesn't exist or isn't visible to the caller |
| 409 | The web address is already used by another post |
| 422 | A value is missing or not acceptable |
| 429 | A visitor without a sign-in asked too many questions |
| 500 | Something unexpected went wrong. The log has the details, the answer doesn't. |
| 503 | PostgreSQL, Redis or Okta can't be reached, or a login isn't configured |

## Database changes

Change the `models.py` of the subject, then create a migration with `alembic revision --autogenerate -m "what changed"` and read it before running it. A test fails when models and migrations differ. Update `doc/database/database-schema.mmd` too.
