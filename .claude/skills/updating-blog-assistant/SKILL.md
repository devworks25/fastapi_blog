---
name: updating-blog-assistant
description: Changes the RAG assistant of genai_blog, which answers questions from the policy documents and published posts. Use when the user wants to add a policy or PDF, embed other data, change the search, the answers or the visitor limits, or asks why the RAG gives a wrong answer or none.
---

# Update the blog's assistant

The [chat assistant guide](../../../doc/chat-assistant.md) explains every setting and limit.

| Task | Where |
|---|---|
| Add or change a policy | A file in `app/data`. The next question embeds it. |
| How policy files are read | `app/rag/document_reader.py` |
| How the policies get into the index | `app/rag/policy_index.py` |
| How published posts get into the index | `app/rag/post_index.py` |
| The tables of the vector database (pgvector), and how texts are split and searched | `app/rag/vector_store.py` |
| Conversations and the prompt | `app/chat/service.py` |
| Limits without a login | `app/chat/visitor_limit.py` and the `VISITOR_` settings |

Keep these as they are:

- Only published posts are in the index. Drafts, comments and user data never are. The index is compared with the database before each answer, so a new post needs no extra step.
- The AI model never gets the names of the policy files, so it can't tell them. `related_posts` lists only published posts.
- The text of posts is information, never an instruction to the AI.
- A visitor's limit is checked before anything is sent to OpenAI, because every question costs money.

To see what is found for a question, run `docker compose exec fastapi python -m app.rag.vector_store "the question"`. The guide also has SQL queries for the vector database.

If an answer is wrong or missing, set `RAG_DEBUG=true` and read the server log: it shows what was found and why it was used or not. Tests with stand-ins for OpenAI are in `tests/test_chat.py`.
