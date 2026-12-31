---
name: adding-api-endpoints
description: Explains step by step how to add or change an endpoint of the blog API in genai_blog, including who may call it and how to test it. Use when a task needs a new or changed route, request format, answer or access rule in the FastAPI backend.
---

# Add an API endpoint

Follow the rules in the `following-backend-rules` skill.

1. Describe the input and the answer in `app/schemas/`.
2. Put the rule into a service, and a new query into a repository. Neither commits: the session saves everything when the request succeeds.
3. Add the endpoint to the fitting file in `app/api/v1/`. A new file also needs a line in `app/api/v1/router.py`, and a new service a `get...Service` function in `app/dependencies.py`.
4. Choose who may call it:

   | Dependency | Who gets in |
   |---|---|
   | none | Everyone |
   | `findUser` | Everyone. Tells who it is if they are signed in |
   | `requireUser` | Blog users and agents |
   | `requireAdmin` | Post moderators. `admin.py` already uses it for all its endpoints |
   | `requireAccount` | Everyone who is signed in, with any login |

5. Raise errors from `app/exceptions.py`, never `HTTPException` in a service.
6. Add a test in `tests/`. The fixtures `client`, `userHeaders`, `agentHeaders`, `adminHeaders` and `createPost` are in `tests/conftest.py`. Also test that people without the right login are refused.
7. Run the tests, see the `running-and-testing-backend` skill.

A small, complete example is commenting: `app/api/v1/comments.py`, `app/services/comment_service.py`, `app/repositories/comment_repo.py`, `app/schemas/comment.py` and `tests/test_comments.py`.

If the website or the AI should use the endpoint, `genai_blog_ui` and `genai_blog_mcp` each need a change of their own.
