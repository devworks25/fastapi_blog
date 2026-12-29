# Coding standards

`tests/test_code_rules.py` checks the first two rules on every test run.

## Function names

Function and method names use camelCase, with no underscores or other special characters. Names say what the function does: `fetchPublishedPosts`, `verifyAccessToken`, `testDraftsStayPrivate`.

**This deliberately differs from [PEP 8](https://peps.python.org/pep-0008/#function-and-variable-names)**, which recommends `snake_case` for Python functions. Linters that check names, such as pep8-naming or Ruff's `N` rules, need `N802` switched off.

The rule is about functions only:

| Item | Style | Example |
|---|---|---|
| Functions and methods | camelCase | `createPost` |
| Classes | PascalCase | `OktaLogin` |
| Constants | Capitals | `MAX_UPLOAD_BYTES` |
| Local variables | camelCase | `loginAttempt` |
| Database columns, settings and API fields | snake_case | `published_at` |
| Python files | snake_case | `post_service.py` |

Python's own special methods, such as `__init__`, would break the rule. The code avoids writing them by using dataclasses, Pydantic models and SQLAlchemy models. Calling a library's snake_case function is fine. There are no exceptions at the moment. If a library ever forces one, list it here and in the test.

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
- Use a plain function unless a class has to remember something.
- A comment explains why something is done, not what the line does.

## Structure

| Place | May use | Holds |
|---|---|---|
| `app/api` | `dependencies.py`, `auth`, `services`, `models`, `schemas` | Endpoints |
| `app/auth` | `core`, `services`, `models`, `schemas` | The two Okta logins |
| `app/core` | `auth`, `models` | Token checks and the log |
| `app/services` | `repositories`, `models`, `schemas` | Blog rules |
| `app/repositories` | `models` | Database queries |
| `app/schemas` | nothing else | JSON formats |
| `app/models` | nothing else | Database tables |

Every folder except `schemas` and `models` may also use `config.py`, `database.py` and `exceptions.py`. A new subject, such as categories, gets one file in each folder that it needs.

## Errors

Expected problems raise an error from `app/exceptions.py`, which carries the HTTP status. The handlers in the same file turn it into JSON with a `detail` message.

| Status | When |
|---|---|
| 400 | A sign-in couldn't be completed |
| 401 | The token is missing, invalid, or belongs to the other login |
| 403 | The caller is known but not allowed |
| 404 | The item doesn't exist or isn't visible to the caller |
| 409 | The web address is already used by another post |
| 422 | A value is missing or not acceptable |
| 503 | PostgreSQL, Redis or Okta can't be reached, or a login isn't configured |

## Database changes

Change `app/models`, then create a migration with `alembic revision --autogenerate -m "what changed"` and read it before running it. A test fails when models and migrations differ. Update `doc/database/database-schema.mmd` too.
