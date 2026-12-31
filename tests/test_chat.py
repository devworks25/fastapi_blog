"""The optional chat assistant, with stand-ins for OpenAI and Tavily."""

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from fastapi import FastAPI
from httpx import AsyncClient

pytest.importorskip("langchain_openai", reason="Install the chat packages to test the chat assistant")

from langchain_core.documents import Document  # noqa: E402
from langchain_core.embeddings import DeterministicFakeEmbedding  # noqa: E402
from langchain_core.messages import AIMessage, ToolMessage  # noqa: E402

from app.auth import service as sign_in  # noqa: E402
from app.auth.okta_logins import loadUserLogin  # noqa: E402
from app.chat import service as chat_service  # noqa: E402
from app.chat import visitor_limit  # noqa: E402
from app.core.config import getSettings  # noqa: E402
from app.core.exceptions import TooManyRequestsError, registerExceptionHandlers  # noqa: E402
from app.main import app, registerRouters  # noqa: E402
from app.post.models import Post  # noqa: E402
from app.rag import document_reader, policy_index, post_index, vector_store  # noqa: E402
from tests.conftest import TEST_SETTINGS, openTestClient  # noqa: E402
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
def emptyVectorDatabase() -> None:
    """Give a test a new vector database. The fixed name protects the real one."""
    settings = getSettings()
    assert settings.pgvector_db == TEST_SETTINGS["PGVECTOR_DB"]
    server = psycopg.connect(
        host=settings.pgvector_host,
        port=settings.pgvector_port,
        dbname="postgres",
        user=settings.pgvector_user,
        password=settings.pgvector_password.get_secret_value(),
        autocommit=True,
    )
    server.execute(f"DROP DATABASE IF EXISTS {settings.pgvector_db} WITH (FORCE)")
    server.execute(f"CREATE DATABASE {settings.pgvector_db}")
    server.close()
    vector_store.createTables()


@pytest.fixture
async def chatClient(
    monkeypatch: pytest.MonkeyPatch,
    emptyVectorDatabase: None,
    emptyDatabase: None,
    okta: FakeOkta,
) -> AsyncIterator[AsyncClient]:
    """Start the chat routes with a temporary index and stand-ins for paid services.

    Args:
        monkeypatch: Pytest's patching helper.
        emptyVectorDatabase: Creates the vector database.
        emptyDatabase: Empties the tables.
        okta: The fake Okta.

    Yields:
        A test client.
    """
    monkeypatch.setattr(vector_store, "MAX_DISTANCE", 1_000_000)
    testPolicies = document_reader.DATA_ROOT / "collections" / "return_test"
    monkeypatch.setattr(document_reader, "DATA_DIR", testPolicies)
    agent = EchoAgent()

    def createEmbeddings(model: str) -> DeterministicFakeEmbedding:
        """Replace OpenAI's embeddings.

        Args:
            model: The requested model.

        Returns:
            Embeddings that need no network.
        """
        return DeterministicFakeEmbedding(size=8)

    def openAgent(canSearchWeb: bool) -> EchoAgent:
        """Replace the language model.

        Args:
            canSearchWeb: Whether the real one would get the web search.

        Returns:
            The stand-in agent.
        """
        return agent

    monkeypatch.setattr(vector_store, "OpenAIEmbeddings", createEmbeddings)
    monkeypatch.setattr(chat_service, "buildAgent", openAgent)
    # The tests count questions in their own Redis database, never in the blog's.
    monkeypatch.setattr(visitor_limit, "openRedis", sign_in.openRedis)
    application = FastAPI()
    registerExceptionHandlers(application)
    registerRouters(application, isChatEnabled=True)
    async with openTestClient(application) as client:
        yield client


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
            The sorted titles of the posts that the assistant finds.
        """
        response = await chatClient.post("/api/v1/chat", json={"question": "Tea?"}, headers=userHeaders)
        assert response.status_code == 200, response.text
        excerpts = post_index.findPostExcerpts("Tea?")
        return sorted(excerpt.metadata["title"] for excerpt in excerpts)

    return askForTitles


def testChatIsOffByDefault() -> None:
    """The main app has no chat endpoint unless it is switched on."""
    assert not [path for path in app.openapi()["paths"] if "chat" in path]


async def testVisitorsCanAsk(chatClient: AsyncClient, adminHeaders: dict[str, str]) -> None:
    """Asking needs no token, but a wrong one is still reported."""
    answer = await chatClient.post("/api/v1/chat", json={"question": "Returns?"})
    assert answer.status_code == 200
    assert answer.json()["answer"] == "Read 3 messages"
    assert (
        await chatClient.post("/api/v1/chat", json={"question": "Hi"}, headers=adminHeaders)
    ).status_code == 401


async def testVisitorConversationsArePrivate(chatClient: AsyncClient, userHeaders: dict[str, str]) -> None:
    """A visitor continues only a conversation whose random ID they were given."""
    chosen = {"question": "Returns?", "session_id": "easy"}
    first = (await chatClient.post("/api/v1/chat", json=chosen)).json()
    assert first["session_id"] != "easy"
    assert (await chatClient.post("/api/v1/chat", json=chosen)).json()["answer"] == "Read 3 messages"
    followUp = {"question": "And receipts?", "session_id": first["session_id"]}
    assert (await chatClient.post("/api/v1/chat", json=followUp)).json()["answer"] == "Read 5 messages"

    # A user's conversation and a visitor's never meet, even with the same ID.
    userAnswer = await chatClient.post("/api/v1/chat", json=followUp, headers=userHeaders)
    assert userAnswer.json()["answer"] == "Read 3 messages"
    ending = {"session_id": first["session_id"]}
    assert (await chatClient.post("/api/v1/chat/end", json=ending)).status_code == 204
    assert (await chatClient.post("/api/v1/chat", json=followUp)).json()["answer"] == "Read 3 messages"
    await chatClient.post("/api/v1/chat/end", json=ending, headers=userHeaders)


async def testVisitorsHaveLimits(
    chatClient: AsyncClient, userHeaders: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Long and too many questions are refused, but not those of signed-in people."""
    monkeypatch.setattr(getSettings(), "visitor_question_length", 10)
    monkeypatch.setattr(getSettings(), "visitor_questions_per_hour", 2)
    monkeypatch.setattr(getSettings(), "visitor_questions_per_day", 3)
    question = {"question": "Returns?"}
    tooLong = await chatClient.post("/api/v1/chat", json={"question": "x" * 11})
    assert tooLong.status_code == 422
    statuses = [(await chatClient.post("/api/v1/chat", json=question)).status_code for _ in range(3)]
    assert statuses == [200, 200, 429]

    # The refused question didn't count for everyone, so one is left for other visitors.
    await visitor_limit.VisitorLimitService("10.0.0.1").countQuestion("Tea?")
    with pytest.raises(TooManyRequestsError, match="Today"):
        await visitor_limit.VisitorLimitService("10.0.0.2").countQuestion("Tea?")
    assert (await chatClient.post("/api/v1/chat", json=question, headers=userHeaders)).status_code == 200


def testVisitorsGetNoWebSearch(monkeypatch: pytest.MonkeyPatch) -> None:
    """The paid web search is only for people who are signed in."""
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    monkeypatch.setenv("TAVILY_API_KEY", "test")
    toolNames = []

    def rememberTools(model: object, tools: list, system_prompt: str) -> None:
        """Note the tools instead of building an agent.

        Args:
            model: The language model.
            tools: The offered tools.
            system_prompt: The rules.
        """
        toolNames.append([tool.name for tool in tools])

    monkeypatch.setattr(chat_service, "createAgent", rememberTools)
    chat_service.buildAgent.cache_clear()
    chat_service.buildAgent(canSearchWeb=False)
    chat_service.buildAgent(canSearchWeb=True)
    chat_service.buildAgent.cache_clear()
    assert toolNames == [["searchKnowledge"], ["searchKnowledge", "tavily_search"]]


async def testConversationsArePrivate(
    chatClient: AsyncClient, okta: FakeOkta, userHeaders: dict[str, str]
) -> None:
    """Follow-ups see earlier messages, but another person with the same ID doesn't."""
    first = (await chatClient.post("/api/v1/chat", json={"question": "Returns?"}, headers=userHeaders)).json()
    assert first["answer"] == "Read 3 messages"
    assert first["related_posts"] == []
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
    monkeypatch.setattr(document_reader, "DATA_DIR", document_reader.DATA_ROOT)
    names = {Path(chunk.metadata["source"]).name for chunk in policy_index.loadChunks()}
    assert names == {"faq.pdf", "payment_policy.pdf", "shipping_policy.pdf"}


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
    originalAddPost = post_index.addPost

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

    monkeypatch.setattr(post_index, "addPost", addOrFail)
    for title in ("Broken", "Fine"):
        body = {"title": title, "content": "Text", "publish": True}
        await chatClient.post("/api/v1/admin/posts", json=body, headers=adminHeaders)
    assert await findPostTitles() == ["Fine"]
    assert await findPostTitles() == ["Broken", "Fine"]
    assert await findPostTitles() == ["Broken", "Fine"]
    assert sorted(embeddedTitles) == ["Broken", "Broken", "Fine"]


def testOnlyUsedPostsAreNamed() -> None:
    """A post is named only if the answer links to it, not if it was merely found."""
    posts = [
        chat_service.describePost(Document(page_content="Text", metadata={"title": title, "link": link}))
        for title, link in (("Green tea", "/green-tea"), ("Tea", "/green"), ("Green tea", "/green-tea"))
    ]
    assert posts[0] == {"title": "Green tea", "url": "/green-tea"}
    found = ToolMessage("[]", tool_call_id="a", name="searchKnowledge", artifact=posts)
    answer = f"See [Green tea]({posts[0]['url']})."
    assert chat_service.findUsedPosts([found], answer) == [posts[0]]


def testBracketsKeepLinkWhole(monkeypatch: pytest.MonkeyPatch) -> None:
    """The model gets a ready link, also for a title with square brackets."""
    post = Document(page_content="[Test] Tea\n\nText", metadata={"title": "[Test] Tea", "link": "/tea"})
    monkeypatch.setattr(chat_service, "findDocuments", lambda query: [])
    monkeypatch.setattr(chat_service, "findPostExcerpts", lambda query: [post])
    excerpts = json.loads(chat_service.searchKnowledge.invoke({"query": "Tea?"}))
    assert excerpts[0]["link"] == "[(Test) Tea](/tea)"
    assert excerpts[0]["text"] == "Text"


def testPiecesOfOnePostAreJoined(monkeypatch: pytest.MonkeyPatch) -> None:
    """The model gets each post once, so it can't list one post as two."""
    pieces = [
        Document(page_content=f"{title}\n\n{text}", metadata={"title": title, "link": f"/{title.lower()}"})
        for title, text in (("Tea", "Green"), ("Coffee", "Black"), ("Tea", "White"))
    ]
    monkeypatch.setattr(chat_service, "findDocuments", lambda query: [])
    monkeypatch.setattr(chat_service, "findPostExcerpts", lambda query: pieces)
    excerpts = json.loads(chat_service.searchKnowledge.invoke({"query": "Drinks?"}))
    assert [excerpt["text"] for excerpt in excerpts] == ["Green\n\n[...]\n\nWhite", "Black"]


async def testPoliciesAreEmbeddedOnce(chatClient: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The policies are paid for once, and replaced when something changes."""
    count = policy_index.updatePolicies()
    embeddedTexts = []
    originalCreate = policy_index.createEmbeddings

    def rememberTexts(texts: list[str]) -> list[str]:
        """Note the texts and embed them.

        Args:
            texts: The texts.

        Returns:
            Their embeddings.
        """
        embeddedTexts.extend(texts)
        return originalCreate(texts)

    monkeypatch.setattr(policy_index, "createEmbeddings", rememberTexts)
    assert policy_index.updatePolicies() == count
    assert embeddedTexts == []
    monkeypatch.setattr(getSettings(), "openai_embedding_model", "another-model")
    assert policy_index.updatePolicies() == count == len(embeddedTexts)
    with vector_store.openConnection() as connection:
        saved = connection.execute("SELECT count(*) FROM policy_chunks").fetchone()
    assert saved["count"] == count


async def testPostsAreReadableInSql(
    chatClient: AsyncClient,
    adminHeaders: dict[str, str],
    findPostTitles: Callable[[], Awaitable[list[str]]],
) -> None:
    """The title, author and link are next to each embedding."""
    body = {"title": "Green tea", "content": "Steep it", "author_name": "Sam", "publish": True}
    await chatClient.post("/api/v1/admin/posts", json=body, headers=adminHeaders)
    await findPostTitles()
    with vector_store.openConnection() as connection:
        row = connection.execute("SELECT title, author, link FROM post_chunks").fetchone()
    link = f"{getSettings().website_url}/posts/green-tea"
    assert row == {"title": "Green tea", "author": "Sam", "link": link}


async def testFileNamesStayInternal(chatClient: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Neither the AI model nor a caller ever gets the name of a document's file."""
    excerpts = chat_service.searchKnowledge.invoke({"query": "Returns?"})
    assert json.loads(excerpts)[0]["kind"] == "document"
    assert "test_policy" not in excerpts
    answer = await chatClient.post("/api/v1/chat", json={"question": "Returns?"})
    assert "test_policy" not in answer.text

    def fail(path: Path) -> None:
        """Act like a broken file.

        Args:
            path: The file.

        Raises:
            ValueError: Always.
        """
        raise ValueError(f"{path} is broken")

    monkeypatch.setattr(policy_index, "loadFile", fail)
    with vector_store.openConnection() as connection:
        connection.execute("DELETE FROM policy_chunks")
    refusal = await chatClient.post("/api/v1/chat", json={"question": "Returns?"})
    assert refusal.status_code == 503
    assert "test_policy" not in refusal.text
