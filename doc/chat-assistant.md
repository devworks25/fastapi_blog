# Chat assistant

The assistant answers questions from the sample shop policies in `app/data`. It is separate from the blog posts and off by default, because every question uses paid OpenAI and Tavily calls.

## Switch it on

Set these in `.env`, then run `docker compose up -d --build`:

```bash
CHAT_ENABLED=true
BLOG_INSTALL_TARGET=.[chat]
OPENAI_API_KEY=...
TAVILY_API_KEY=...
```

The API then has two more endpoints. Both need a blog user token:

| Endpoint | Purpose |
|---|---|
| `POST /api/v1/chat` | Ask a question. Send the returned `session_id` again for follow-ups. |
| `POST /api/v1/chat/end` | Delete a conversation. Otherwise it expires after 30 minutes without a question. |

Conversations are private to each account.

## Documents

The default collection, `faq_documents`, reads the files directly in `app/data`. Any other collection reads only `app/data/collections/<name>` and has its own index and conversations. `RAG_COLLECTION` selects the collection at startup.

The first question builds the index. To build it beforehand:

```bash
docker compose exec fastapi python -m app.services.faq_service
```

Restart the app after changing documents. Use a new collection when changing to an embedding model with a different vector size.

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
