# fastapi_blog
A blog application built with FastAPI, providing a fast, modern, and efficient backend for creating, managing, and publishing blog posts.

# Rag

ingestion

docker compose exec fastapi python -m app.model.rag_retrieval


#Build or update app in docker

docker compose build fastapi

## Check FAQ retrieval

The default collection, `faq_documents`, reads files directly under `app/data`.
Other collections read only `app/data/collections/<name>` and have separate
Chroma storage, index manifests and Redis history. The server selects the
collection at startup. Changing a chat session ID does not switch collections.

With the other services already running, start a temporary foreground API on
port 8001 from the existing image. The application directory is bind-mounted.

```bash
docker compose run --rm --no-deps -p 127.0.0.1:8001:8000 -e RAG_COLLECTION=return_test -e RAG_DEBUG=true fastapi
```

In another terminal, send a question. The first request indexes the fixture
and uses the configured embedding and chat APIs.

```bash
curl -sS http://localhost:8001/chat -H 'Content-Type: application/json' \
  -d '{"question":"What is the fictional company return period and what proof is required?"}'
```

Expect 14 days from purchase and a valid purchase receipt. Check that
`sources` lists only `test_policy.txt`. This is a retrieval baseline.
Sources report FAQ matches for this turn, including any follow-up FAQ searches.
They do not prove which passages the model relied on. Stop the temporary API
with Ctrl+C. The regular service on port 8000 keeps its original collection.

- `RAG_DEBUG=true` logs filenames, chunk IDs, distances, acceptance decisions
  and tool names. Leave it off when filenames are sensitive.
- `RAG_MAX_DISTANCE` defaults to 1.5 for Chroma's squared L2 distance with
  normalized OpenAI embeddings. Lower values reject more matches. Calibrate
  against known relevant and irrelevant questions before deployment.
- Restart the API after changing indexed files. Use a new collection when
  changing embedding dimensions.
