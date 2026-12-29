"""The HTML pages and their forms."""

from collections.abc import Callable
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from tests.fakeOkta import FakeOkta
from tests.testLogin import readFormToken, signIn


def testAdminWritesAndPublishes(client: TestClient, okta: FakeOkta) -> None:
    """The editor saves a draft with an image, publishes, unpublishes and deletes it."""
    signIn(client, okta, "admin", "/admin/login")
    formToken = readFormToken(client.get("/admin/posts/new").text)
    picture = BytesIO()
    Image.new("RGB", (40, 30), "teal").save(picture, "PNG")
    form = {"formToken": formToken, "title": "From the editor", "content": "Hello", "tags": "Python, , Web"}
    created = client.post("/admin/posts", data=form, files={"coverFile": ("a.png", picture.getvalue(), "image/png")})
    assert created.status_code == 303, created.text
    postPath = created.headers["location"].split("/edit")[0]
    editor = client.get(created.headers["location"]).text
    assert "Changes saved." in editor and "/media/" in editor and "Python, Web" in editor
    assert client.get("/posts/from-the-editor").status_code == 404

    client.post(postPath, data={**form, "slug": "from-the-editor", "action": "publish"})
    page = client.get("/posts/from-the-editor").text
    assert "Person 00u1" in page
    assert "From the editor" in client.get("/").text

    client.post(f"{postPath}/unpublish", data={"formToken": formToken})
    assert client.get("/posts/from-the-editor").status_code == 404
    client.post(f"{postPath}/delete", data={"formToken": formToken})
    assert client.get(f"{postPath}/edit").status_code == 404


def testEditorKeepsTextAfterMistake(client: TestClient, okta: FakeOkta) -> None:
    """A refused form shows the problem and everything that was typed."""
    signIn(client, okta, "admin", "/admin/login")
    formToken = readFormToken(client.get("/admin/posts/new").text)
    response = client.post("/admin/posts", data={"formToken": formToken, "title": "", "content": "Long text"})
    assert response.status_code == 422
    assert "Title: is required." in response.text and "Long text" in response.text


def testAdminFormsNeedToken(client: TestClient, okta: FakeOkta) -> None:
    """A form sent from another site is refused."""
    signIn(client, okta, "admin", "/admin/login")
    form = {"title": "Forged", "content": "x", "formToken": "wrong"}
    assert client.post("/admin/posts", data=form).status_code == 403


def testPreviewIsSanitized(client: TestClient, okta: FakeOkta) -> None:
    """The preview shows what readers would see."""
    signIn(client, okta, "admin", "/admin/login")
    formToken = readFormToken(client.get("/admin").text)
    form = {"formToken": formToken, "content": "# Hi\n<script>alert(1)</script>"}
    preview = client.post("/admin/preview", data=form).text
    assert "<h1>Hi</h1>" in preview and "<script>" not in preview


def testUserCommentsOnPage(client: TestClient, okta: FakeOkta, createPost: Callable[..., dict]) -> None:
    """A signed-in user comments, sees mistakes explained, and deletes the comment."""
    slug = createPost()["slug"]
    signIn(client, okta, "user", f"/login?next=/posts/{slug}")
    formToken = readFormToken(client.get(f"/posts/{slug}").text)
    path = f"/posts/{slug}/comments"
    assert client.post(path, data={"body": "Forged"}).status_code == 403
    assert client.post(path, data={"formToken": formToken, "body": " "}).status_code == 422
    posted = client.post(path, data={"formToken": formToken, "body": "<b>Great</b>"})
    assert posted.headers["location"] == f"/posts/{slug}#comment-1"
    assert "&lt;b&gt;Great&lt;/b&gt;" in client.get(f"/posts/{slug}").text
    assert "Great" in client.get("/profile").text
    client.post("/comments/1/delete", data={"formToken": formToken})
    assert "Great" not in client.get(f"/posts/{slug}").text


def testAdminModeratesOnPage(
    client: TestClient, okta: FakeOkta, createPost: Callable[..., dict], userHeaders: dict[str, str]
) -> None:
    """Hiding a comment removes it from the post page."""
    slug = createPost()["slug"]
    client.post(f"/api/v1/posts/{slug}/comments", json={"body": "Spam here"}, headers=userHeaders)
    signIn(client, okta, "admin", "/admin/login")
    formToken = readFormToken(client.get("/admin/comments").text)
    client.post("/admin/comments/1/hide", data={"formToken": formToken})
    assert "Spam here" not in client.get(f"/posts/{slug}").text
    assert "Spam here" in client.get("/admin/comments").text


def testErrorPagesAreReadable(client: TestClient) -> None:
    """Browsers get a page and API clients get JSON."""
    page = client.get("/nothing-here")
    assert page.status_code == 404 and "Page not found" in page.text
    assert client.get("/api/v1/nothing").json() == {"detail": "There's nothing at this address."}
    assert client.get("/?page=0").status_code == 422


def testSecurityHeaders(client: TestClient) -> None:
    """Pages forbid foreign scripts and framing."""
    policy = client.get("/").headers["content-security-policy"]
    assert "default-src 'self'" in policy and "frame-ancestors 'none'" in policy
    assert "https://okta.test" in policy


def testHealth(client: TestClient) -> None:
    """The health check names each part."""
    assert client.get("/health").json() == {"status": "healthy", "database": "ok", "redis": "ok"}
