---
name: running-and-testing-backend
description: Starts, checks and tests genai_blog, the blog's FastAPI backend with PostgreSQL, pgvector and Redis, in Docker. Use when the user asks to run or restart the backend or its containers, run the backend tests or read its log, or when port 8000 or the API doesn't answer.
---

# Run and test the backend

Run these in the `genai_blog` folder:

```bash
docker compose up -d --build                          # start, or apply a changed .env
docker compose exec fastapi alembic upgrade head      # create or upgrade the tables
docker compose logs -f fastapi                        # read the log
docker compose run --rm --build tests                 # run all tests
curl http://localhost:8000/health                     # check the database and Redis
```

- Changes in `app/` reload the running API at once. A new package in `pyproject.toml` needs a new build.
- Back up the database before you upgrade tables that hold posts.
- The tests use their own databases and a stand-in for Okta, so they never touch real posts or accounts.
- Run the tests before every commit. They also check function names and docstrings. If one fails, fix the cause and run them again until all pass.

| Problem | Solution |
|---|---|
| The start stops and names a setting | Add it to `.env`, as in `.env.example` |
| Health says `migration needed` | Upgrade the tables, see above |
| The assistant refuses a correct OpenAI key | A variable in your shell wins over `.env`. Start with `env -u OPENAI_API_KEY docker compose up -d` |

More are in the [setup guide](../../../doc/setup-guide.md#common-problems) and, for logins, in the [Okta guide](../../../doc/okta-setup.md#if-something-goes-wrong).
