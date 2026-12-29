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

You need administrator access to an Okta organization. The two logins use separate settings from start to finish.

Custom authorization servers require Okta's API Access Management, which is [an optional add-on for production organizations](https://developer.okta.com/docs/concepts/auth-servers/). The free Integrator plan includes one custom server, named `default`. [Okta says](https://support.okta.com/help/s/article/Custom-auth-server-creation-restriction-customer-FAQ?language=en_US) that paid plans need API Access Management for more than that one. Its pages don't say whether the free plan allows a second, so try **Add Authorization Server** first. If not, see [Only one authorization server](#only-one-authorization-server).

### Create the group

1. Go to **Directory > Groups** and add a group named `blog-admins`.
2. Add yourself and any other administrator.

### Create the two applications

Go to **Applications and Resources > Applications > Create App Integration**. If Okta asks, choose **Classic experience**. Then choose **OIDC - OpenID Connect** and **Web Application**, and create both:

| Setting | Blog users | Administrators |
|---|---|---|
| Name | Blog Web | Blog Admin |
| Grant type | Authorization Code | Authorization Code |
| Sign-in redirect URI | `http://localhost:8000/auth/user/callback` | `http://localhost:8000/auth/admin/callback` |
| Assignments | Everyone who may comment | Only the `blog-admins` group |

After saving, open each application's **General** tab and click **Edit** under **Client Credentials**. Set **Client authentication** to **Client secret**, and switch on **Proof Key for Code Exchange (PKCE)**. The blog works without that switch, but with it Okta refuses sign-ins that lack PKCE.

### Create the two authorization servers

Go to **Security > API > Authorization Servers > Add Authorization Server** and create both:

| Setting | Blog users | Administrators |
|---|---|---|
| Name | Blog Users | Blog Admins |
| Audience | `api://blog-user` | `api://blog-admin` |

On **Blog Users**, open **Access Policies** and add a policy. Choose **The following clients** and enter **Blog Web** only. Then add a rule that allows the Authorization Code grant, any user assigned the app, and the scopes `openid`, `profile` and `email`. Without a policy and a rule, Okta refuses every sign-in.

On **Blog Admins**, do the same for the client **Blog Admin** only, with two differences in the rule:

- Limit it to users who are assigned the app and are a member of `blog-admins`.
- Choose a short access token lifetime, such as one hour. Someone removed from the group keeps access until their token expires.

Then open **Claims** on **Blog Admins** and add the claim the blog checks:

| Field | Value |
|---|---|
| Name | `groups` |
| Include in token type | Access Token |
| Value type | Groups |
| Filter | Equals `blog-admins` |
| Include in | Any scope |

### Copy the values

Put these in `.env`. The issuer is the **Issuer URI** on each server's settings page. Copy it exactly, including the `/oauth2/...` part. The address without it belongs to Okta's own server, whose tokens an application can't check. Client ID and secret are on each application's **General** tab.

```bash
OKTA_USER_ISSUER=https://your-org.okta.com/oauth2/...
OKTA_USER_CLIENT_ID=
OKTA_USER_CLIENT_SECRET=
OKTA_ADMIN_ISSUER=https://your-org.okta.com/oauth2/...
OKTA_ADMIN_CLIENT_ID=
OKTA_ADMIN_CLIENT_SECRET=
```

Run `docker compose up -d` to apply them.

### Check both logins

1. Open http://localhost:8000/auth/user/login in a browser and sign in. The answer is JSON with an `access_token`.
2. Send the token to a user endpoint. It returns your profile:

   ```bash
   curl http://localhost:8000/api/v1/me -H "Authorization: Bearer PASTE_THE_TOKEN"
   ```

3. Send the same token to http://localhost:8000/api/v1/admin/me. The answer must be 401.
4. Open http://localhost:8000/auth/admin/login and sign in as a member of `blog-admins`. This token works for `/api/v1/admin/me`, and gets 401 from `/api/v1/me`.
5. Try the admin login with an account outside the group. Okta or the API must refuse it.

### Only one authorization server

Both logins can share a server if you set `OKTA_ALLOW_SHARED_ISSUER=true` and use the same issuer for both. Set both audiences to that server's audience, and give each application its own policy.

This is weaker. The logins are then kept apart by client ID and the admin group, and no longer by issuer, signing key and audience.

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
| `OKTA_USER_ISSUER` | Empty | Issuer URI of the Blog Users server |
| `OKTA_USER_AUDIENCE` | `api://blog-user` | Audience of the Blog Users server |
| `OKTA_USER_CLIENT_ID` | Empty | Client ID of Blog Web |
| `OKTA_USER_CLIENT_SECRET` | Empty | Client secret of Blog Web |
| `OKTA_ADMIN_ISSUER` | Empty | Issuer URI of the Blog Admins server |
| `OKTA_ADMIN_AUDIENCE` | `api://blog-admin` | Audience of the Blog Admins server |
| `OKTA_ADMIN_CLIENT_ID` | Empty | Client ID of Blog Admin |
| `OKTA_ADMIN_CLIENT_SECRET` | Empty | Client secret of Blog Admin |
| `OKTA_ADMIN_GROUP` | `blog-admins` | Group that every administrator must be in |
| `OKTA_ALLOW_SHARED_ISSUER` | `false` | Allows one server for both logins |

A login with empty values is switched off, and its endpoints answer 503. The app refuses to start if both logins use the same client ID, or share an issuer without the last setting.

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

Reading posts needs no token. For the other endpoints, sign in as shown in [Check both logins](#check-both-logins) and send the `access_token` in the `Authorization: Bearer` header. For example, this publishes a post:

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
2. In Okta, create two applications of the type **Single-Page Application**, one for users and one for administrators. Add each one to the access policy of its own authorization server. If the browser blocks the app's calls to Okta, add its address under **Security > API > Trusted Origins** with the type **CORS**.
3. Put their client IDs in `OKTA_USER_CLIENT_ID` and `OKTA_ADMIN_CLIENT_ID`, and leave both client secrets empty. A browser app can't keep a secret.
4. In the React app, sign in with the authorization code flow with PKCE, for example with Okta's React library. Use `prompt=login` for administrators, so that they always enter their password.

The API checks signature, issuer, audience, client, expiry and admin group of these tokens as before. That an administrator signed in within the last five minutes is only checked by the built-in sign-in, so step 4 matters. Because each login accepts one client ID, the built-in sign-in addresses under `/auth` stop working once the React app takes over.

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

- Set `BASE_URL` to the public `https://` address, and add that address to both Okta applications.
- Serve the app through a web server that handles HTTPS. The ports in `docker-compose.yml` are open to your own computer only.
- Remove `--reload` and the two source folders under `volumes` in the `fastapi` service.
- Back up the database and the `media` volume regularly.

## Common problems

| What you see | What to do |
|---|---|
| Health says `migration needed` | Run `docker compose exec fastapi alembic upgrade head`. |
| "The user login isn't configured yet" | Fill in the issuer, client ID and secret of that login, then run `docker compose up -d`. |
| Okta reports a wrong redirect URI | Compare it with the callback in the application. Scheme, port and path must match `BASE_URL` exactly. |
| Okta reports that the policy failed | Add an access policy for that client on that login's authorization server. |
| "This area is for blog administrators only" | Check the group membership and the `groups` claim in the access token. |
| "The sign-in couldn't be verified" | Check that issuer and audience belong to the same authorization server, and that the computer's clock is right. |
| The app stops at startup | Run `docker compose logs fastapi`. The last lines name the wrong setting. |
