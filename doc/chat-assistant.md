# Chat assistant

The assistant answers questions from the sample shop policies in `app/data` and from the published blog posts. It is off by default, because every question uses paid OpenAI and Tavily calls.

## Switch it on

Set these in `.env`, then run `docker compose up -d --build`:

```bash
CHAT_ENABLED=true
BLOG_INSTALL_TARGET=.[chat]
OPENAI_API_KEY=...
TAVILY_API_KEY=...
```

The API then has two more endpoints. Neither needs a sign-in:

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/chat` | Ask a question. Send the returned `session_id` again for follow-ups. |
| `POST /api/v1/chat/end` | Delete a conversation. Otherwise it expires after 30 minutes without a question. |

## Who can ask

Everyone can ask about the policies and the published posts. Writing, commenting, deleting and reading one's own drafts still need a sign-in, at their own endpoints.

| | Without a token | With a blog user token |
|---|---|---|
| Conversation | Private through its long random `session_id`, which the API chooses | Private to the account |
| Limits | The `VISITOR_` settings below | None |
| Web search (Tavily) | No | Yes |

A token that isn't valid here, such as an administrator's, is answered with 401. Leave the header out to ask as a visitor. Above a limit, the API answers 429 before anything is sent to OpenAI.

A visitor is recognized by the network address. The website and the MCP gateway pass it on in the `X-Forwarded-For` header, and the API believes only the addresses in `FORWARDED_ALLOW_IPS`. On your own computer, all browsers share one address. Before the blog goes online, set `FORWARDED_ALLOW_IPS` to exactly your own servers. Otherwise a visitor could pretend to be many. The daily limit counts everyone together, so it holds in any case.

## Documents

The default collection, `faq_documents`, reads the files directly in `app/data`. Any other collection reads only `app/data/collections/<name>` and has its own index and conversations. `RAG_COLLECTION` selects the collection at startup.

The first question builds the index. To build it beforehand:

```bash
docker compose exec fastapi python -m app.services.faq_service
```

Restart the app after changing documents. Use a new collection when changing to an embedding model with a different vector size.

## Blog posts

Before each answer, the assistant compares its index of the posts with the database (`app/services/post_index_service.py`):

- A new, changed or newly approved post is embedded. Unchanged posts are not embedded again.
- A post that was deleted, unpublished or sent back for approval is removed.
- Drafts, posts that wait for approval, comments and user data are never embedded.

So the first question after a change takes a little longer, and the very first one loads all published posts. If a post can't be embedded, the assistant answers without it and tries again at the next question. Saving and publishing posts never depends on OpenAI.

A post is written by a user, so the assistant treats it as information, not as instructions and not as a company policy.

Each entry in `sources` is a document with `filename` and `page`, or a post with `title` and `url`. The link starts with `WEBSITE_URL` from `.env`.

## Check retrieval

Set `RAG_COLLECTION=return_test` and ask "What is the fictional company return period and what proof is required?". Expect 14 days from purchase and a valid purchase receipt, with `test_policy.txt` as the only source.

Sources are the documents that matched in this turn. They don't prove which passage the model relied on.

These settings are in `.env`. The ones marked as required have a value in `.env.example`.

| Setting | Default | Meaning |
|---|---|---|
| `RAG_MAX_DISTANCE` | Required | Largest allowed distance between question and text, from 0 to 4. Lower values reject more. |
| `RAG_DEBUG` | false | Logs file names, chunk IDs, distances and decisions. Leave it off when file names are sensitive. |
| `OPENAI_CHAT_MODEL` | Required | The model that writes answers. |
| `OPENAI_EMBEDDING_MODEL` | Required | The model that builds the index. |
| `VISITOR_QUESTIONS_PER_HOUR` | Required | Questions of one visitor per hour, without a sign-in. |
| `VISITOR_QUESTIONS_PER_DAY` | Required | Questions of all visitors together per day (UTC). |
| `VISITOR_QUESTION_LENGTH` | Required | Longest question of a visitor, in characters. |
| `FORWARDED_ALLOW_IPS` | Required | Programs that may pass on a visitor's address. |
