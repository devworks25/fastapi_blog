# FastAPI Blog

The API of a blog, built with FastAPI and PostgreSQL. Anyone can read posts, signed-in users comment, and administrators write and moderate. Users and administrators sign in through two separate logins, which share one Okta application. There is no user interface in this project. A separate frontend, such as a React app, can use the API.

## Start it

You need Docker. Copy `.env.example` to `.env`, fill in the passwords, then run:

```bash
docker compose up -d --build
docker compose exec fastapi alembic upgrade head
```

If you already have posts, make a backup before the second command. The [setup guide](doc/setup-guide.md) shows how.

| Address | What it is |
|---|---|
| http://localhost:8000/health | Whether the database and Redis work |
| http://localhost:8000/api/v1/posts | The published posts |
| http://localhost:8000/auth/user/login | Sign-in for blog users. New people sign up on the same Okta page. |
| http://localhost:8000/auth/user/signup | Starts a sign-up for Okta's form in the React app (POST) |
| http://localhost:8000/auth/agent/login | Sign-in for agents, who so far have the access of blog users |
| http://localhost:8000/auth/admin/login | Sign-in for administrators |
| http://localhost:8000/openapi.json | The description of every endpoint, which tools such as Postman can import |

Reading works right away. Signing in needs Okta. The [Okta guide](doc/okta-setup.md) explains every step.

## Find your way around

```text
app/
  main.py            Puts the application together. Start reading here.
  config.py          Settings from the .env file
  database.py        Session manager for PostgreSQL, and Redis
  dependencies.py    Prepares the session, the caller and the services
  exceptions.py      Errors and the JSON format they all share
  middleware.py      Request log, security headers and access for a frontend
  api/
    router.py        Collects all endpoints
    v1/              Endpoints: auth, posts, comments, users, admin, chat
  auth/              The Okta logins
  core/              Token checks (security.py) and the log (logging.py)
  models/            Database tables
  schemas/           JSON formats
  services/          The rules of the blog, one class per subject
  repositories/      Database queries, one class per table
migrations/          Changes to the database tables
tests/               Automated tests
doc/                 Guides and diagrams
```

A request goes from an endpoint in `api` to a service, then to a repository, and then to the database. The design follows [this FastAPI guide](https://dev.to/datanestdigital/production-ready-fastapi-project-structure-2026-guide-b1g), and the [coding standards](doc/coding-standards.md#design) say where it differs. A second version of the API would get its own folder, `api/v2`, next to `v1`.

## Test it

```bash
docker compose run --rm --build tests
```

The tests use their own databases and a stand-in for Okta, so they never touch your posts or your Okta account.

## Documentation

- [Skills](.claude/skills) for Claude Code: the rules and the common tasks of this project
- [Okta setup](doc/okta-setup.md): from creating an account to the sign-up and all logins working
- [Setup guide](doc/setup-guide.md): environment variables, upgrades and common problems
- [Diagrams](doc/README.md): architecture, database, UML models and flows
- [Coding standards](doc/coding-standards.md): function names, docstrings and code structure
- The AI agents of the website's chat are in the `genai_blog_mcp` project, in `docs/chat-agents.md`
- [Chat assistant](doc/chat-assistant.md): the optional assistant that answers from the policies and the published posts
