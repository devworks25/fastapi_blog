"""Reading, writing and publishing posts through the API."""

from collections.abc import Awaitable, Callable
from io import BytesIO

import pytest
from httpx import AsyncClient
from PIL import Image


async def testDraftsStayPrivate(
    client: AsyncClient, createPost: Callable[..., Awaitable[dict]], adminHeaders: dict[str, str]
) -> None:
    """Drafts are missing from every public address until published."""
    draft = await createPost(title="Secret plans", tags=["Hidden"], publish=False)
    assert (await client.get("/api/v1/posts")).json()["total"] == 0
    assert (await client.get("/api/v1/tags")).json() == []
    for path in ("/api/v1/posts/secret-plans", "/api/v1/posts/secret-plans/comments"):
        assert (await client.get(path)).status_code == 404

    published = (await client.post(f"/api/v1/admin/posts/{draft['id']}/publish", headers=adminHeaders)).json()
    assert (await client.get("/api/v1/posts/secret-plans")).status_code == 200
    await client.post(f"/api/v1/admin/posts/{draft['id']}/unpublish", headers=adminHeaders)
    assert (await client.get("/api/v1/posts/secret-plans")).status_code == 404
    again = (await client.post(f"/api/v1/admin/posts/{draft['id']}/publish", headers=adminHeaders)).json()
    assert again["published_at"] == published["published_at"]


async def testUpdateSavesEveryField(
    client: AsyncClient, createPost: Callable[..., Awaitable[dict]], adminHeaders: dict[str, str]
) -> None:
    """An edit keeps all fields, which the first version of the app lost."""
    post = await createPost()
    changes = {
        "title": "New title",
        "content": "New content",
        "summary": "New summary",
        "slug": "new-address",
        "author_name": "New author",
        "cover_image": "https://example.com/a.png",
        "tags": ["Python", "Web"],
    }
    response = await client.put(f"/api/v1/admin/posts/{post['id']}", json=changes, headers=adminHeaders)
    assert response.status_code == 200
    stored = (await client.get("/api/v1/posts/new-address")).json()
    assert {name: stored[name] for name in changes if name != "tags"} == {
        name: value for name, value in changes.items() if name != "tags"
    }
    assert [tag["name"] for tag in stored["tags"]] == ["Python", "Web"]
    assert stored["status"] == "published"


async def testListsArePagedFilteredAndSearched(
    client: AsyncClient, createPost: Callable[..., Awaitable[dict]]
) -> None:
    """Paging, tags and search work together, newest first."""
    for number in range(3):
        await createPost(title=f"Post {number}", tags=["Python"] if number else ["100% Go"])
    first = (await client.get("/api/v1/posts", params={"page_size": 2})).json()
    assert first["total"] == 3
    assert [post["title"] for post in first["data"]] == ["Post 2", "Post 1"]
    assert (await client.get("/api/v1/posts", params={"tag": "python"})).json()["total"] == 2
    assert (await client.get("/api/v1/posts", params={"search": "post 1"})).json()["total"] == 1
    assert (await client.get("/api/v1/posts", params={"search": "%"})).json()["total"] == 0
    assert (await client.get("/api/v1/tags")).json()[0] == {
        "name": "Python",
        "slug": "python",
        "post_count": 2,
    }


async def testEmptyListIsNotAnError(client: AsyncClient) -> None:
    """A blog without posts answers normally."""
    assert (await client.get("/api/v1/posts")).json() == {"data": [], "total": 0, "page": 1, "page_size": 10}


async def testSlugsAreUnique(
    client: AsyncClient, createPost: Callable[..., Awaitable[dict]], adminHeaders: dict[str, str]
) -> None:
    """Equal titles get numbered addresses, and a chosen address must be free."""
    assert [(await createPost(title="Same Title"))["slug"] for number in range(3)] == [
        "same-title",
        "same-title-2",
        "same-title-3",
    ]
    assert (await createPost(title="नमस्ते दुनिया"))["slug"] == "नमस्ते-दुनिया"
    assert (await client.get("/api/v1/posts/नमस्ते-दुनिया")).status_code == 200
    body = {"title": "Other", "content": "x", "slug": "same-title"}
    assert (await client.post("/api/v1/admin/posts", json=body, headers=adminHeaders)).status_code == 409


@pytest.mark.parametrize(
    "changes",
    [
        {"title": " "},
        {"content": ""},
        {"cover_image": "javascript:alert(1)"},
        {"tags": ["!!!"]},
        {"slug": "---"},
    ],
)
async def testInvalidPostsAreRefused(
    client: AsyncClient, adminHeaders: dict[str, str], changes: dict
) -> None:
    """Bad values get 422 and store nothing."""
    body = {"title": "A", "content": "B", **changes}
    assert (await client.post("/api/v1/admin/posts", json=body, headers=adminHeaders)).status_code == 422
    assert (await client.get("/api/v1/admin/posts", headers=adminHeaders)).json()["total"] == 0


async def testDeletingPostRemovesComments(
    client: AsyncClient,
    createPost: Callable[..., Awaitable[dict]],
    adminHeaders: dict[str, str],
    userHeaders: dict[str, str],
) -> None:
    """A deleted post takes its comments along."""
    post = await createPost()
    await client.post(f"/api/v1/posts/{post['slug']}/comments", json={"body": "Hi"}, headers=userHeaders)
    assert (await client.delete(f"/api/v1/admin/posts/{post['id']}", headers=adminHeaders)).status_code == 204
    assert (await client.get("/api/v1/admin/comments", headers=adminHeaders)).json()["total"] == 0
    assert (await client.delete(f"/api/v1/admin/posts/{post['id']}", headers=adminHeaders)).status_code == 404


@pytest.mark.parametrize("imageFormat", ["JPEG", "PNG", "WEBP", "AVIF"])
async def testImageUpload(client: AsyncClient, adminHeaders: dict[str, str], imageFormat: str) -> None:
    """Images are stored as WebP and served. Other files are refused."""
    picture = BytesIO()
    Image.new("RGB", (3000, 1000), "teal").save(picture, imageFormat)
    files = {"file": ("a.png", picture.getvalue(), "image/png")}
    response = await client.post("/api/v1/admin/images", files=files, headers=adminHeaders)
    assert response.status_code == 201
    stored = await client.get(response.json()["path"])
    storedPicture = Image.open(BytesIO(stored.content))
    assert (storedPicture.format, storedPicture.size) == ("WEBP", (2000, 667))
    for content in (b"<svg onload=alert(1)>", picture.getvalue()[:200], b"x" * (8 * 1024 * 1024 + 1)):
        files = {"file": ("a.png", content, "image/png")}
        assert (
            await client.post("/api/v1/admin/images", files=files, headers=adminHeaders)
        ).status_code == 422
