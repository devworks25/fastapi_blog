---
name: following-backend-rules
description: Gives the coding rules, folder structure and settings of genai_blog, the blog's FastAPI backend. Use before writing, changing or reviewing Python code there, when asked where something belongs or how to name it, and when adding a setting, port or address to the backend's .env.
---

# Backend rules

The full version is in the [coding standards](../../../doc/coding-standards.md).

## Rules

- **No hardcoded settings.** Addresses, ports, model names and limits come from `.env`.
- **Asking is free, changing needs a login.** Questions answered from the policies and published posts need no token. Writing, editing, commenting and deleting do.
- **Only your own.** People change and delete only their own posts and comments. Post moderators (`admin` in the code) approve, hide and delete.
- **New posts and comments wait for approval.** An edited post waits again. Only comments by post moderators appear at once.
- **Internal details stay internal.** Never return or show file names of the policies. Link to published posts instead.
- **No AI agents here.** Their code is only in the `genai_blog_mcp` project, which uses this API through its MCP tools.
- **camelCase functions**, never starting with an underscore, each with a full docstring. Files, columns, settings and JSON fields use snake_case. `tests/test_code_rules.py` checks the names and docstrings.
- **Simple code.** Small functions, clear names, few files. No new file in the project's main folder unless a tool needs it there.
- **No secrets** in code, documents or commits. This repository is public.

## Structure

Every subject has its own folder in `app/`: `account`, `auth`, `chat`, `comment`, `image`, `post` and `rag`. A request passes through its files in this order:

| File | Holds |
|---|---|
| `router.py`, `admin_router.py` | Endpoints. Short: read the request, call one service, return its answer |
| `service.py` | The rules of the subject |
| `repository.py` | Database queries |
| `models.py` | Database tables |

`schemas.py` holds the JSON formats. `core/` holds what all subjects share: settings, database and errors. `main.py` connects the routers and protects everything below `/admin`. `rag/` reads and searches the policies and posts in the vector database, and `chat/` uses it for its conversations.

## Add a setting

1. Add a field to `Settings` in `app/core/config.py`, without a default if the blog can't work without it.
2. Add it to `.env`, and with a comment to `.env.example`, which the tests read. Never commit `.env`.
3. Pass it on under `environment` of the `fastapi` service in `docker-compose.yml`, as `${NAME:?}` if it is required.
4. Explain it in the [setup guide](../../../doc/setup-guide.md#3-environment-variables).

A new `APP_NAME` makes Docker start with empty storage for images and Redis, so ask before changing it.
