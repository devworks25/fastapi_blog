# Setup guide

## 1. Start the blog

You need Docker with Docker Compose.

1. Copy `.env.example` to `.env`. If you already have a `.env`, keep it and add the variables it lacks from the tables below.
2. Fill in `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `PGADMIN_DEFAULT_EMAIL` and `PGADMIN_DEFAULT_PASSWORD`.
3. Start the containers:

   ```bash
   docker compose up -d --build
   ```

4. If this database already holds posts, [back it up first](#upgrade-a-blog-with-existing-posts).
5. Create or upgrade the tables:

   ```bash
   docker compose exec fastapi alembic upgrade head
   ```

6. Open http://localhost:8000/health. It should say `healthy`.

Migrations never run by themselves, so an update can't change your data before you have a backup.

## 2. Connect Okta

Follow [Okta setup, step by step](okta-setup.md). You need one Okta account with one application, which serves both logins. The guide starts with creating the account and ends with both logins working.

## 3. Environment variables

"Required" means the containers don't start properly without it. Docker Compose reads all of them from `.env`.

### Blog

| Variable | Default | Purpose |
|---|---|---|
| `APP_NAME` | Required | Start of every container name |
| `BLOG_NAME` | FastAPI Blog | Name in the API description |
| `BASE_URL` | `http://localhost:8000` | Public address. Okta redirects are built from it, and `https://` limits the sign-in cookie to HTTPS. |
| `ALLOWED_ORIGINS` | Empty | Websites that may call the API from a browser, written as a list: `["http://localhost:3000"]` |

### Okta

| Variable | Default | Purpose |
|---|---|---|
| `OKTA_ISSUER` | Empty | Issuer address of the authorization server |
| `OKTA_AUDIENCE` | `api://blog` | Audience of the authorization server |
| `OKTA_CLIENT_ID` | Empty | Client ID of the application |
| `OKTA_CLIENT_SECRET` | Empty | Client secret of the application |
| `OKTA_ADMIN_GROUP` | `blog-admins` | Group that every administrator must be in |
| `OKTA_SIGNUP_CLIENT_ID` | Empty | Client ID of the small application that creates new users |
| `OKTA_SIGNUP_PRIVATE_KEY` | Empty | Its private key in JSON format, between single quotes |
| `OKTA_USER_GROUP_ID` | Empty | ID of the group that new users join. It starts with `00g`. |

The last three are only for the sign-up, see [step 14 of the Okta guide](okta-setup.md#step-14-let-new-users-sign-up). While they are empty, `POST /auth/user/signup` answers 503 and everything else works.

While the others are empty, signing in is switched off, and the endpoints that need it answer 503.

### Database, Redis and pgAdmin

| Variable | Default | Purpose |
|---|---|---|
| `POSTGRES_VERSION` | Required | Image, such as `postgres:17`. Keep your current major version for an existing database. |
| `POSTGRES_HOST` | Required | Name of the database container on the Docker network |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | Required | Database name and login |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` | `20`, `10` | Database connections that stay open, and extra ones for busy moments |
| `REDIS_VERSION` | Required | Image, 6.2 or newer, such as `redis:7` |
| `REDIS_HOST` | Required | Name of the Redis container on the Docker network |
| `REDIS_PASSWORD` | Required | Redis password |
| `PGADMIN_VERSION`, `PGADMIN_HOST` | Required | Image and container name of pgAdmin |
| `PGADMIN_DEFAULT_EMAIL`, `PGADMIN_DEFAULT_PASSWORD` | Required | pgAdmin login at http://localhost:5050 |

### Without Docker

Docker Compose sets these itself. They matter only when you run the app directly.

| Variable | Default | Purpose |
|---|---|---|
| `DB_HOST`, `DB_PORT` | `127.0.0.1`, `5432` | Database address |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD` | `fastapi_blog`, `fastapi_user`, empty | Database name and login |
| `REDIS_HOST`, `REDIS_PORT` | `localhost`, `6379` | Redis address |
| `REDIS_URL` | Empty | Complete Redis address, used instead of the separate values |
| `MEDIA_ROOT` | `media` in the project | Folder for uploaded images |

### Chat assistant

`CHAT_ENABLED`, `BLOG_INSTALL_TARGET`, `OPENAI_API_KEY`, `OPENAI_CHAT_MODEL`, `OPENAI_EMBEDDING_MODEL`, `TAVILY_API_KEY`, `RAG_COLLECTION`, `RAG_MAX_DISTANCE` and `RAG_DEBUG` are explained in [Chat assistant](chat-assistant.md).

### No longer used

`BLOG_REQUIREMENTS`, `MONGO_VERSION`, `MONGO_HOST`, `MONGO_DB`, `MONGO_ROOT_USER`, `MONGO_ROOT_PASSWORD` and `PINECONE_API_KEY` can be deleted from an older `.env`.

## Upgrade a blog with existing posts

1. Back up the database:

   ```bash
   docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc "$POSTGRES_DB"' > blog-backup.dump
   ```

2. Check that the file isn't empty, then upgrade:

   ```bash
   docker compose up -d --build --remove-orphans
   docker compose exec fastapi alembic upgrade head
   ```

`--remove-orphans` removes the old MongoDB and DynamoDB containers. Their files under `data-sync` stay.

Posts keep their ID, text, dates, author and image. Published posts stay published, unpublished ones become drafts, and every post gets a web address made from its title. Old images that aren't an `https://` address are kept as they are, so a frontend has to decide how to handle them.

To return to the backup, undo the upgrade and then restore. This deletes accounts, tags, comments and every change made since the backup.

```bash
docker compose exec fastapi alembic downgrade 0001
docker compose stop fastapi
docker compose exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < blog-backup.dump
```

### API changes

| Before | Now |
|---|---|
| `/posts` | `/api/v1/posts`, in pages and without the full content |
| `/posts/{id}` | `/api/v1/posts/{slug}` |
| `/posts/latest` | `/api/v1/posts?page_size=1` |
| Create, edit and delete under `/posts`, open to anyone | `/api/v1/admin/posts`, administrators only |
| `/` as health check | Unchanged, and also at `/health` |
| `/chat` | `/api/v1/chat`, when switched on |
| `/docs` | Removed. Import `/openapi.json` into a tool such as Postman. |
| `published`, `author`, `image` | `status`, `author_name`, `cover_image` |
| 404 for an empty list | 200 with an empty list |

## Call the API

Import http://localhost:8000/openapi.json into a tool such as Postman to get every endpoint with its fields.

Reading posts needs no token. For the other endpoints, sign in as shown in [steps 10 and 11 of the Okta guide](okta-setup.md#step-10-sign-in-as-a-blog-user) and send the `access_token` in the `Authorization: Bearer` header. For example, this publishes a post:

```bash
curl http://localhost:8000/api/v1/admin/posts \
  -H "Authorization: Bearer PASTE_THE_ADMIN_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title": "My first post", "content": "Hello!", "tags": ["News"], "publish": true}'
```

The API keeps no session, so there is no sign-out endpoint. A token works until it expires, and `expires_in` says in how many seconds that is. Then sign in again.

## Connect a React app later

The React app signs people in with Okta itself and sends the token to this API.

1. Set `ALLOWED_ORIGINS` to a list with the address of the React app, such as `["http://localhost:3000"]`. Browsers block its requests otherwise.
2. In Okta, create one application of the type **Single-Page Application** and add it to the access policy of the authorization server. If the browser blocks the app's calls to Okta, add its address under **Security > API > Trusted Origins** with the type **CORS**.
3. Put its client ID in `OKTA_CLIENT_ID` and leave `OKTA_CLIENT_SECRET` empty. A browser app can't keep a secret.
4. In the React app, sign in with the authorization code flow with PKCE, for example with Okta's React library. Ask for the scopes `openid profile email`. For administrators, add the scope `blog.admin` and `prompt=login`, so that they always enter their password.

The API checks signature, issuer, audience, client, expiry, scope and admin group of these tokens as before. That an administrator signed in within the last five minutes is only checked by the built-in sign-in, so step 4 matters. Because the API accepts one client ID, the built-in sign-in addresses under `/auth` stop working once the React app takes over.

### Sign-up form

The form sends its five fields as JSON:

```js
const response = await fetch("http://localhost:8000/auth/user/signup", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    first_name: "Asha",
    last_name: "Rao",
    email: "asha@example.com",
    password: "...",
    confirm_password: "...",
  }),
});
```

| Status | What the form should do |
|---|---|
| 201 | Send the person to the login. `sign_in_url` holds the address of the built-in one. |
| 409 | Say that this email address already has an account, and offer the login |
| 422 | Show `error.message`. If there are `error.details`, show each one next to its field, such as `body.email`. |
| 429 | Ask the person to try again in an hour |
| 503 | Sign-up isn't configured, or Okta or Redis can't be reached |

Post and comment text comes back exactly as it was written. If the React app shows it as Markdown or HTML, it must clean it first, for example with DOMPurify, so that nobody can place a script in a comment.

## Run without Docker

You need Python 3.12, PostgreSQL and Redis 6.2 or newer. Set the variables from [Without Docker](#without-docker), then:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --no-access-log
pytest
```

The tests create databases named `fastapi_blog_test_...`, so the database user needs permission to create databases.

## Before you publish the blog

- Set `BASE_URL` to the public `https://` address, and add both callbacks with that address to the Okta application.
- Serve the app through a web server that handles HTTPS. The ports in `docker-compose.yml` are open to your own computer only.
- Remove `--reload` and the two source folders under `volumes` in the `fastapi` service.
- Sign-up allows 10 tries per hour from one IP address and 100 in total. Behind a web server, start uvicorn with `--forwarded-allow-ips` set to that server's address. Otherwise all visitors count as one.
- Protect the sign-up form with a CAPTCHA before many people use it. The limits only slow programs down.
- Back up the database and the `media` volume regularly.

## Common problems

For problems with signing in, see [the Okta guide](okta-setup.md#if-something-goes-wrong).

| What you see | What to do |
|---|---|
| Health says `migration needed` | Run `docker compose exec fastapi alembic upgrade head`. |
| The app stops at startup | Run `docker compose logs fastapi`. The last lines name the wrong setting. |
