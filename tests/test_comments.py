"""Writing, deleting and moderating comments."""

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.auth.okta_logins import loadUserLogin
from tests.fake_okta import FakeOkta


def testCommentLifecycle(
    client: TestClient,
    okta: FakeOkta,
    createPost: Callable[..., dict],
    userHeaders: dict[str, str],
    adminHeaders: dict[str, str],
) -> None:
    """Only the author deletes a comment, and an admin can hide and show it."""
    path = f"/api/v1/posts/{createPost()['slug']}/comments"
    comment = client.post(path, json={"body": " Nice! "}, headers=userHeaders)
    assert comment.status_code == 201
    assert comment.json()["body"] == "Nice!"
    assert "email" not in client.get(path).text
    commentId = comment.json()["id"]

    client.post(f"/api/v1/admin/comments/{commentId}/hide", headers=adminHeaders)
    assert client.get(path).json() == []
    client.post(f"/api/v1/admin/comments/{commentId}/show", headers=adminHeaders)
    assert len(client.get(path).json()) == 1

    otherToken = okta.createAccessToken(loadUserLogin(), "00u2")
    otherHeaders = {"Authorization": f"Bearer {otherToken}"}
    assert client.delete(f"/api/v1/comments/{commentId}", headers=otherHeaders).status_code == 403
    assert client.delete(f"/api/v1/comments/{commentId}", headers=userHeaders).status_code == 204
    assert client.get(path).json() == []


@pytest.mark.parametrize("body", ["", "   ", "x" * 2001])
def testCommentLengthIsChecked(
    client: TestClient, createPost: Callable[..., dict], userHeaders: dict[str, str], body: str
) -> None:
    """Empty and overlong comments are refused."""
    path = f"/api/v1/posts/{createPost()['slug']}/comments"
    assert client.post(path, json={"body": body}, headers=userHeaders).status_code == 422


def testCommentingNeedsLogin(client: TestClient, createPost: Callable[..., dict]) -> None:
    """Anonymous readers can't comment."""
    path = f"/api/v1/posts/{createPost()['slug']}/comments"
    assert client.post(path, json={"body": "Hi"}).status_code == 401


def testDraftsTakeNoComments(
    client: TestClient, createPost: Callable[..., dict], userHeaders: dict[str, str]
) -> None:
    """A draft looks missing to commenters."""
    path = f"/api/v1/posts/{createPost(publish=False)['slug']}/comments"
    assert client.post(path, json={"body": "Hi"}, headers=userHeaders).status_code == 404
