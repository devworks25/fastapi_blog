"""Reading, writing and publishing posts through the API."""

from collections.abc import Callable
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image


def testDraftsStayPrivate(client: TestClient, createPost: Callable[..., dict], adminHeaders: dict[str, str]) -> None:
    """Drafts are missing from every public address until published."""
    draft = createPost(title="Secret plans", tags=["Hidden"], publish=False)
    assert client.get("/api/v1/posts").json()["total"] == 0
    assert client.get("/api/v1/tags").json() == []
    for path in ("/api/v1/posts/secret-plans", "/api/v1/posts/secret-plans/comments", "/posts/secret-plans"):
        assert client.get(path).status_code == 404
    assert "Secret plans" not in client.get("/").text

    published = client.post(f"/api/v1/admin/posts/{draft['id']}/publish", headers=adminHeaders).json()
    assert client.get("/api/v1/posts/secret-plans").status_code == 200
    client.post(f"/api/v1/admin/posts/{draft['id']}/unpublish", headers=adminHeaders)
    assert client.get("/api/v1/posts/secret-plans").status_code == 404
    again = client.post(f"/api/v1/admin/posts/{draft['id']}/publish", headers=adminHeaders).json()
    assert again["published_at"] == published["published_at"]


def testUpdateSavesEveryField(
    client: TestClient, createPost: Callable[..., dict], adminHeaders: dict[str, str]
) -> None:
    """An edit keeps all fields, which the first version of the app lost."""
    post = createPost()
    changes = {
        "title": "New title", "content": "New content", "summary": "New summary", "slug": "new-address",
        "author_name": "New author", "cover_image": "https://example.com/a.png", "tags": ["Python", "Web"],
    }
    response = client.put(f"/api/v1/admin/posts/{post['id']}", json=changes, headers=adminHeaders)
    assert response.status_code == 200
    stored = client.get("/api/v1/posts/new-address").json()
    assert {name: stored[name] for name in changes if name != "tags"} == {
        name: value for name, value in changes.items() if name != "tags"
    }
    assert [tag["name"] for tag in stored["tags"]] == ["Python", "Web"]
    assert stored["status"] == "published"


def testListsArePagedFilteredAndSearched(client: TestClient, createPost: Callable[..., dict]) -> None:
    """Paging, tags and search work together, newest first."""
    for number in range(3):
        createPost(title=f"Post {number}", tags=["Python"] if number else ["100% Go"])
    first = client.get("/api/v1/posts", params={"page_size": 2}).json()
    assert first["total"] == 3
    assert [post["title"] for post in first["data"]] == ["Post 2", "Post 1"]
    assert client.get("/api/v1/posts", params={"tag": "python"}).json()["total"] == 2
    assert client.get("/api/v1/posts", params={"search": "post 1"}).json()["total"] == 1
    assert client.get("/api/v1/posts", params={"search": "%"}).json()["total"] == 0
    assert client.get("/api/v1/tags").json()[0] == {"name": "Python", "slug": "python", "post_count": 2}


def testEmptyListIsNotAnError(client: TestClient) -> None:
    """A blog without posts answers normally."""
    assert client.get("/api/v1/posts").json() == {"data": [], "total": 0, "page": 1, "page_size": 10}
    assert client.get("/").status_code == 200


def testSlugsAreUnique(client: TestClient, createPost: Callable[..., dict], adminHeaders: dict[str, str]) -> None:
    """Equal titles get numbered addresses, and a chosen address must be free."""
    assert [createPost(title="Same Title")["slug"] for number in range(3)] == [
        "same-title", "same-title-2", "same-title-3",
    ]
    assert createPost(title="नमस्ते दुनिया")["slug"] == "नमस्ते-दुनिया"
    assert client.get("/posts/नमस्ते-दुनिया").status_code == 200
    body = {"title": "Other", "content": "x", "slug": "same-title"}
    assert client.post("/api/v1/admin/posts", json=body, headers=adminHeaders).status_code == 409


@pytest.mark.parametrize(
    "changes",
    [{"title": " "}, {"content": ""}, {"cover_image": "javascript:alert(1)"}, {"tags": ["!!!"]}, {"slug": "---"}],
)
def testInvalidPostsAreRefused(client: TestClient, adminHeaders: dict[str, str], changes: dict) -> None:
    """Bad values get 422 and store nothing."""
    body = {"title": "A", "content": "B", **changes}
    assert client.post("/api/v1/admin/posts", json=body, headers=adminHeaders).status_code == 422
    assert client.get("/api/v1/admin/posts", headers=adminHeaders).json()["total"] == 0


def testContentIsSanitized(client: TestClient, createPost: Callable[..., dict]) -> None:
    """Scripts in titles and content never reach the page as code."""
    content = "**bold** <script>alert(1)</script> [x](javascript:alert(1)) ![y](https://e.test/i.png)"
    post = createPost(title="<img src=x onerror=alert(1)>", content=content)
    page = client.get(f"/posts/{post['slug']}").text
    assert "<strong>bold</strong>" in page
    assert "<script>alert" not in page and "<img src=x" not in page and 'href="javascript' not in page


def testDeletingPostRemovesComments(
    client: TestClient, createPost: Callable[..., dict], adminHeaders: dict[str, str], userHeaders: dict[str, str]
) -> None:
    """A deleted post takes its comments along."""
    post = createPost()
    client.post(f"/api/v1/posts/{post['slug']}/comments", json={"body": "Hi"}, headers=userHeaders)
    assert client.delete(f"/api/v1/admin/posts/{post['id']}", headers=adminHeaders).status_code == 204
    assert client.get("/api/v1/admin/comments", headers=adminHeaders).json()["total"] == 0
    assert client.delete(f"/api/v1/admin/posts/{post['id']}", headers=adminHeaders).status_code == 404


def testImageUpload(client: TestClient, adminHeaders: dict[str, str]) -> None:
    """Images are stored as WebP and served. Other files are refused."""
    picture = BytesIO()
    Image.new("RGB", (3000, 1000), "teal").save(picture, "PNG")
    files = {"file": ("a.png", picture.getvalue(), "image/png")}
    response = client.post("/api/v1/admin/images", files=files, headers=adminHeaders)
    assert response.status_code == 201
    stored = client.get(response.json()["path"])
    assert Image.open(BytesIO(stored.content)).size == (2000, 667)
    for content in (b"<svg onload=alert(1)>", picture.getvalue()[:200], b"x" * (8 * 1024 * 1024 + 1)):
        files = {"file": ("a.png", content, "image/png")}
        assert client.post("/api/v1/admin/images", files=files, headers=adminHeaders).status_code == 422
