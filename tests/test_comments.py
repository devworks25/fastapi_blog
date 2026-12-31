"""Writing, deleting and moderating comments."""

from collections.abc import Awaitable, Callable

import pytest
from httpx import AsyncClient

from app.auth.okta_logins import loadUserLogin
from tests.fake_okta import FakeOkta


async def testCommentLifecycle(
    client: AsyncClient,
    okta: FakeOkta,
    createPost: Callable[..., Awaitable[dict]],
    userHeaders: dict[str, str],
    adminHeaders: dict[str, str],
) -> None:
    """Only the author deletes a comment, and an admin can hide and show it."""
    path = f"/api/v1/posts/{(await createPost())['slug']}/comments"
    comment = await client.post(path, json={"body": " Nice! "}, headers=userHeaders)
    assert comment.status_code == 201
    assert comment.json()["body"] == "Nice!"
    assert "email" not in (await client.get(path)).text
    commentId = comment.json()["id"]

    await client.post(f"/api/v1/admin/comments/{commentId}/hide", headers=adminHeaders)
    assert (await client.get(path)).json() == []
    await client.post(f"/api/v1/admin/comments/{commentId}/show", headers=adminHeaders)
    assert len((await client.get(path)).json()) == 1

    otherToken = okta.createAccessToken(loadUserLogin(), "00u2")
    otherHeaders = {"Authorization": f"Bearer {otherToken}"}
    assert (await client.delete(f"/api/v1/comments/{commentId}", headers=otherHeaders)).status_code == 403
    assert (await client.delete(f"/api/v1/comments/{commentId}", headers=userHeaders)).status_code == 204
    assert (await client.get(path)).json() == []


@pytest.mark.parametrize("body", ["", "   ", "x" * 2001])
async def testCommentLengthIsChecked(
    client: AsyncClient, createPost: Callable[..., Awaitable[dict]], userHeaders: dict[str, str], body: str
) -> None:
    """Empty and overlong comments are refused."""
    path = f"/api/v1/posts/{(await createPost())['slug']}/comments"
    assert (await client.post(path, json={"body": body}, headers=userHeaders)).status_code == 422


async def testCommentingNeedsLogin(client: AsyncClient, createPost: Callable[..., Awaitable[dict]]) -> None:
    """Anonymous readers can't comment."""
    path = f"/api/v1/posts/{(await createPost())['slug']}/comments"
    assert (await client.post(path, json={"body": "Hi"})).status_code == 401


async def testDraftsTakeNoComments(
    client: AsyncClient, createPost: Callable[..., Awaitable[dict]], userHeaders: dict[str, str]
) -> None:
    """A draft looks missing to commenters."""
    path = f"/api/v1/posts/{(await createPost(publish=False))['slug']}/comments"
    assert (await client.post(path, json={"body": "Hi"}, headers=userHeaders)).status_code == 404


async def testCommentsWaitForApproval(
    client: AsyncClient,
    createPost: Callable[..., Awaitable[dict]],
    userHeaders: dict[str, str],
    adminHeaders: dict[str, str],
) -> None:
    """A user's comment is hidden until an admin shows it, and an admin's answer is public."""
    path = f"/api/v1/posts/{(await createPost())['slug']}/comments"
    waiting = (await client.post(path, json={"body": "Question?"}, headers=userHeaders)).json()
    assert waiting["is_hidden"] is True
    assert (await client.get(path)).json() == []

    answer = (await client.post(path, json={"body": "Answer."}, headers=adminHeaders)).json()
    assert (answer["is_hidden"], answer["account"]["role"]) == (False, "admin")
    waitingPath = "/api/v1/admin/comments?is_hidden=true"
    assert [item["id"] for item in (await client.get(waitingPath, headers=adminHeaders)).json()["data"]] == [
        waiting["id"]
    ]

    await client.post(f"/api/v1/admin/comments/{waiting['id']}/show", headers=adminHeaders)
    assert len((await client.get(path)).json()) == 2
    adminPath = f"/api/v1/admin/comments/{waiting['id']}"
    assert (await client.delete(adminPath, headers=adminHeaders)).status_code == 204
    assert (await client.delete(adminPath, headers=adminHeaders)).status_code == 404
    assert [item["id"] for item in (await client.get(path)).json()] == [answer["id"]]
