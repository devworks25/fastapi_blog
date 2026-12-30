"""Blog users who write their own posts."""

from io import BytesIO

from httpx import AsyncClient
from PIL import Image

from app.auth.okta_logins import loadUserLogin
from tests.fake_okta import FakeOkta

OWN_POSTS = "/api/v1/me/posts"
POST_BODY = {"title": "My trip", "content": "It was sunny."}


async def testOwnPostWaitsForApproval(
    client: AsyncClient, userHeaders: dict[str, str], adminHeaders: dict[str, str]
) -> None:
    """A user's post is public only after approval, and waits again after a change."""
    # "publish" and "author_name" must not let anybody skip the approval or use another name.
    body = {**POST_BODY, "publish": True, "author_name": "Someone Else"}
    created = await client.post(OWN_POSTS, json=body, headers=userHeaders)
    assert created.status_code == 201
    post = created.json()
    assert post["status"] == "draft"
    assert post["author_name"] != "Someone Else"
    publicPath = f"/api/v1/posts/{post['slug']}"
    assert (await client.get(publicPath)).status_code == 404

    await client.post(f"/api/v1/admin/posts/{post['id']}/publish", headers=adminHeaders)
    assert (await client.get(publicPath)).status_code == 200

    changes = {**POST_BODY, "content": "Buy this!", "author_name": "Someone Else"}
    changed = (await client.put(f"{OWN_POSTS}/{post['id']}", json=changes, headers=userHeaders)).json()
    assert (changed["status"], changed["content"]) == ("draft", "Buy this!")
    assert changed["author_name"] == post["author_name"]
    assert (await client.get(publicPath)).status_code == 404


async def testOwnPostsStayPrivate(
    client: AsyncClient, okta: FakeOkta, userHeaders: dict[str, str], adminHeaders: dict[str, str]
) -> None:
    """Nobody else can find, change or delete a user's post through these endpoints."""
    post = (await client.post(OWN_POSTS, json=POST_BODY, headers=userHeaders)).json()
    path = f"{OWN_POSTS}/{post['id']}"
    otherHeaders = {"Authorization": f"Bearer {okta.createAccessToken(loadUserLogin(), '00u2')}"}
    assert (await client.get(OWN_POSTS, headers=otherHeaders)).json()["total"] == 0
    assert (await client.get(path, headers=otherHeaders)).status_code == 404
    assert (await client.put(path, json=POST_BODY, headers=otherHeaders)).status_code == 404
    assert (await client.delete(path, headers=otherHeaders)).status_code == 404

    for headers in ({}, adminHeaders):
        assert (await client.get(OWN_POSTS, headers=headers)).status_code == 401
        assert (await client.post(OWN_POSTS, json=POST_BODY, headers=headers)).status_code == 401

    assert (await client.get(OWN_POSTS, headers=userHeaders)).json()["total"] == 1
    assert (await client.delete(path, headers=userHeaders)).status_code == 204
    assert (await client.get(OWN_POSTS, headers=userHeaders)).json()["total"] == 0


async def testUserUploadsCoverImage(
    client: AsyncClient, userHeaders: dict[str, str], adminHeaders: dict[str, str]
) -> None:
    """A user can store a cover image and use it in a post. Nobody else can use this endpoint."""
    picture = BytesIO()
    Image.new("RGB", (300, 100), "teal").save(picture, "PNG")
    files = {"file": ("a.png", picture.getvalue(), "image/png")}
    response = await client.post("/api/v1/me/images", files=files, headers=userHeaders)
    assert response.status_code == 201
    imagePath = response.json()["path"]
    assert (await client.get(imagePath)).status_code == 200
    body = {**POST_BODY, "cover_image": imagePath}
    assert (await client.post(OWN_POSTS, json=body, headers=userHeaders)).json()["cover_image"] == imagePath

    badFiles = {"file": ("a.png", b"<svg onload=alert(1)>", "image/png")}
    assert (await client.post("/api/v1/me/images", files=badFiles, headers=userHeaders)).status_code == 422
    for headers in ({}, adminHeaders):
        assert (await client.post("/api/v1/me/images", files=files, headers=headers)).status_code == 401
