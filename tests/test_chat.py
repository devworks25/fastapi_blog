"""The optional chat assistant, with stand-ins for OpenAI and Tavily."""

from collections.abc import AsyncIterator
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

pytest.importorskip("langchain_chroma", reason="Install the chat packages to test the chat assistant")

from langchain_core.embeddings import DeterministicFakeEmbedding  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402

from app.api.v1 import chat  # noqa: E402
from app.auth.okta_logins import loadUserLogin  # noqa: E402
from app.exceptions import registerExceptionHandlers  # noqa: E402
from app.main import app  # noqa: E402
from app.services import chat_service, faq_service  # noqa: E402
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
    application = FastAPI()
    registerExceptionHandlers(application)
    application.include_router(chat.router, prefix="/api/v1")
    async with openTestClient(application) as client:
        yield client
    faq_service.openVectorStore.cache_clear()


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
    assert first["sources"] == [{"filename": "test_policy.txt", "page": None}]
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
