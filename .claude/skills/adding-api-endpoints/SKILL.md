---
name: adding-api-endpoints
description: Adds or changes an endpoint of the blog API in genai_blog, from schema and service to access rule and test. Use when the user asks for a new API, route or endpoint, a new field in an API answer, or a change to who may call it.
---

# Add an API endpoint

Follow the rules in the `following-backend-rules` skill.

1. Describe the input and the answer in the `schemas.py` of the subject, such as `app/post/schemas.py`.
2. Put the rule into a service, and a new query into a repository. Neither commits: the session saves everything when the request succeeds.
3. Add the endpoint to the subject's `router.py`, or to its `admin_router.py` if only post moderators may use it. A new router also needs a line in `registerRouters` in `app/main.py`, and a new service a `get...Service` function at the end of its `service.py`.
4. Choose who may call it:

   | Dependency | Who gets in |
   |---|---|
   | none | Everyone |
   | `findUser` | Everyone. Tells who it is if they are signed in |
   | `requireUser` | Blog users and agents |
   | `requireAdmin` | Post moderators. `app/main.py` already adds it to every endpoint below `/admin` |
   | `requireAccount` | Everyone who is signed in, with any login |

5. Raise errors from `app/core/exceptions.py`, never `HTTPException` in a service.
6. Add a test in `tests/`. The fixtures `client`, `userHeaders`, `agentHeaders`, `adminHeaders` and `createPost` are in `tests/conftest.py`. Also test that people without the right login are refused.
7. Run the tests, see the `running-and-testing-backend` skill.

A small, complete example is commenting: the folder `app/comment/` and `tests/test_comments.py`.

If the website or the AI should use the endpoint, `genai_blog_ui` and `genai_blog_mcp` each need a change of their own.
