"""The optional chat assistant, with stand-ins for OpenAI and Tavily."""

from collections.abc import AsyncIterator, Awaitable, Callable
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

pytest.importorskip("langchain_chroma", reason="Install the chat packages to test the chat assistant")

from langchain_core.documents import Document  # noqa: E402
from langchain_core.embeddings import DeterministicFakeEmbedding  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402

from app.api.v1 import admin, chat, my_posts  # noqa: E402
from app.auth.okta_logins import loadUserLogin  # noqa: E402
from app.config import getSettings  # noqa: E402
from app.exceptions import registerExceptionHandlers  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Post  # noqa: E402
from app.services import chat_service, faq_service, post_index_service  # noqa: E402
from tests.conftest import openTestClient  # noqa: E402
from tests.fake_okta import FakeOkta  # noqa: E402


class EchoAgent:
    """Answers with the number of messages it was given."""

    def invoke(self, state: dict) -> dict:
        """Add an answer to the messages.

        Args:
            state: The agent's input.

        Returns:
            The messages with one answer added.
        """
        messages = state["messages"]
        return {"messages": [*messages, AIMessage(content=f"Read {len(messages)} messages")]}


@pytest.fixture
async def chatClient(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
    emptyDatabase: None,
    okta: FakeOkta,
) -> AsyncIterator[AsyncClient]:
    """Start the chat routes with a temporary index and stand-ins for paid services.

    Args:
        monkeypatch: Pytest's patching helper.
        tmp_path_factory: Pytest's folder helper.
        emptyDatabase: Empties the tables.
        okta: The fake Okta.

    Yields:
        A test client.
    """
    folder = tmp_path_factory.mktemp("chroma")
    monkeypatch.setattr(faq_service, "CHROMA_DIR", folder)
    monkeypatch.setattr(faq_service, "MANIFEST_PATH", folder / "index_manifest.json")
    monkeypatch.setattr(faq_service, "MAX_DISTANCE", 1_000_000)
    monkeypatch.setattr(faq_service, "DATA_DIR", faq_service.DATA_ROOT / "collections" / "return_test")
    agent = EchoAgent()

    def createEmbeddings(model: str) -> DeterministicFakeEmbedding:
        """Replace OpenAI's embeddings.

        Args:
            model: The requested model.

        Returns:
            Embeddings that need no network.
        """
        return DeterministicFakeEmbedding(size=8)

    def openAgent() -> EchoAgent:
        """Replace the language model.

        Returns:
            The stand-in agent.
        """
        return agent

    monkeypatch.setattr(faq_service, "OpenAIEmbeddings", createEmbeddings)
    monkeypatch.setattr(chat_service, "buildAgent", openAgent)
    faq_service.openVectorStore.cache_clear()
    post_index_service.openPostStore.cache_clear()
    application = FastAPI()
    registerExceptionHandlers(application)
    for module in (chat, admin, my_posts):
        application.include_router(module.router, prefix="/api/v1")
    async with openTestClient(application) as client:
        yield client
    faq_service.openVectorStore.cache_clear()
    post_index_service.openPostStore.cache_clear()


@pytest.fixture
def findPostTitles(
    chatClient: AsyncClient, userHeaders: dict[str, str]
) -> Callable[[], Awaitable[list[str]]]:
    """Give a test a quick way to see which posts the assistant finds.

    Args:
        chatClient: The test client.
        userHeaders: The blog user's header.

    Returns:
        A function that asks a question and returns the titles of the posts found.
    """

    async def askForTitles() -> list[str]:
        """Ask a question. Every indexed text matches, because the test allows any distance.

        Returns:
            The sorted titles of the posts among the sources.
        """
        response = await chatClient.post("/api/v1/chat", json={"question": "Tea?"}, headers=userHeaders)
        assert response.status_code == 200, response.text
        return sorted(source["title"] for source in response.json()["sources"] if source["title"])

    return askForTitles


def testChatIsOffByDefault() -> None:
    """The main app has no chat endpoint unless it is switched on."""
    assert not [path for path in app.openapi()["paths"] if "chat" in path]


async def testChatNeedsUserToken(chatClient: AsyncClient, adminHeaders: dict[str, str]) -> None:
    """Anonymous callers can't spend OpenAI credit."""
    assert (await chatClient.post("/api/v1/chat", json={"question": "Hi"})).status_code == 401
    assert (
        await chatClient.post("/api/v1/chat", json={"question": "Hi"}, headers=adminHeaders)
    ).status_code == 401


async def testConversationsArePrivate(
    chatClient: AsyncClient, okta: FakeOkta, userHeaders: dict[str, str]
) -> None:
    """Follow-ups see earlier messages, but another person with the same ID doesn't."""
    first = (await chatClient.post("/api/v1/chat", json={"question": "Returns?"}, headers=userHeaders)).json()
    assert first["answer"] == "Read 3 messages"
    assert first["sources"] == [{"filename": "test_policy.txt", "page": None, "title": None, "url": None}]
    followUp = {"question": "And receipts?", "session_id": first["session_id"]}
    assert (await chatClient.post("/api/v1/chat", json=followUp, headers=userHeaders)).json()[
        "answer"
    ] == "Read 5 messages"

    otherToken = okta.createAccessToken(loadUserLogin(), "00u2")
    otherHeaders = {"Authorization": f"Bearer {otherToken}"}
    assert (await chatClient.post("/api/v1/chat", json=followUp, headers=otherHeaders)).json()[
        "answer"
    ] == "Read 3 messages"

    for headers in (userHeaders, otherHeaders):
        ending = {"session_id": first["session_id"]}
        assert (await chatClient.post("/api/v1/chat/end", json=ending, headers=headers)).status_code == 204
    assert (await chatClient.post("/api/v1/chat", json=followUp, headers=userHeaders)).json()[
        "answer"
    ] == "Read 3 messages"
    await chatClient.post("/api/v1/chat/end", json=ending, headers=userHeaders)


def testSamplePdfsAreReadable(monkeypatch: pytest.MonkeyPatch) -> None:
    """The default collection's PDF files can be split into pieces."""
    monkeypatch.setattr(faq_service, "DATA_DIR", faq_service.DATA_ROOT)
    sources = {chat_service.describeSource(chunk)["filename"] for chunk in faq_service.loadChunks()}
    assert sources == {"faq.pdf", "payment_policy.pdf", "shipping_policy.pdf"}


def testAnswerIsRequired() -> None:
    """An agent that stops without answering is reported."""
    with pytest.raises(RuntimeError):
        chat_service.readAnswer([SimpleNamespace(content="tool output")])


async def testOnlyPublishedPostsAreFound(
    chatClient: AsyncClient,
    adminHeaders: dict[str, str],
    findPostTitles: Callable[[], Awaitable[list[str]]],
) -> None:
    """The assistant follows every change: publish, edit, unpublish and delete."""
    address = "/api/v1/admin/posts"
    draft = {"title": "Secret tea", "content": "Not ready"}
    assert (await chatClient.post(address, json=draft, headers=adminHeaders)).status_code == 201
    newPost = {"title": "Green tea", "content": "Steep it briefly", "publish": True}
    post = (await chatClient.post(address, json=newPost, headers=adminHeaders)).json()
    assert await findPostTitles() == ["Green tea"]

    postAddress = f"{address}/{post['id']}"
    edited = {"title": "Black tea", "content": "Steep it longer"}
    assert (await chatClient.put(postAddress, json=edited, headers=adminHeaders)).status_code == 200
    assert await findPostTitles() == ["Black tea"]
    await chatClient.post(f"{postAddress}/unpublish", headers=adminHeaders)
    assert await findPostTitles() == []
    await chatClient.post(f"{postAddress}/publish", headers=adminHeaders)
    assert await findPostTitles() == ["Black tea"]
    assert (await chatClient.delete(postAddress, headers=adminHeaders)).status_code == 204
    assert await findPostTitles() == []


async def testUserPostsWaitForApproval(
    chatClient: AsyncClient,
    adminHeaders: dict[str, str],
    userHeaders: dict[str, str],
    findPostTitles: Callable[[], Awaitable[list[str]]],
) -> None:
    """A user's post is found after its approval, and hidden again after the user edits it."""
    body = {"title": "My tea", "content": "Drink it hot"}
    post = (await chatClient.post("/api/v1/me/posts", json=body, headers=userHeaders)).json()
    assert await findPostTitles() == []
    await chatClient.post(f"/api/v1/admin/posts/{post['id']}/publish", headers=adminHeaders)
    assert await findPostTitles() == ["My tea"]
    await chatClient.put(f"/api/v1/me/posts/{post['id']}", json=body, headers=userHeaders)
    assert await findPostTitles() == []


async def testOnlyChangedPostsAreEmbedded(
    chatClient: AsyncClient,
    adminHeaders: dict[str, str],
    findPostTitles: Callable[[], Awaitable[list[str]]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each version is paid for once. A failure hides one post and is tried again."""
    embeddedTitles = []
    originalAddPost = post_index_service.addPost

    def addOrFail(post: Post) -> None:
        """Note the post, and fail the first time for the broken one.

        Args:
            post: The post to embed.

        Raises:
            ConnectionError: For the first attempt with the broken post.
        """
        embeddedTitles.append(post.title)
        if embeddedTitles.count("Broken") == 1 and post.title == "Broken":
            raise ConnectionError("OpenAI is away")
        originalAddPost(post)

    monkeypatch.setattr(post_index_service, "addPost", addOrFail)
    for title in ("Broken", "Fine"):
        body = {"title": title, "content": "Text", "publish": True}
        await chatClient.post("/api/v1/admin/posts", json=body, headers=adminHeaders)
    assert await findPostTitles() == ["Fine"]
    assert await findPostTitles() == ["Broken", "Fine"]
    assert await findPostTitles() == ["Broken", "Fine"]
    assert sorted(embeddedTitles) == ["Broken", "Broken", "Fine"]


def testPostSourceHasLink() -> None:
    """A post is named by its title and its address on the website."""
    post = Document(page_content="Text", metadata={"title": "Green tea", "slug": "green-tea"})
    source = chat_service.describeSource(post)
    assert (source["filename"], source["title"]) == (None, "Green tea")
    assert source["url"] == f"{getSettings().website_url}/posts/green-tea"
