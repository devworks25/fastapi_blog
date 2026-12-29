"""Stores the FAQ documents as searchable vectors in Chroma."""

import hashlib
import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings

from .ingestion import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    COLLECTION_NAME,
    DATA_DIR,
    createFingerprint,
    loadChunks,
)

CHROMA_DIR = DATA_DIR / "chroma_db"
MANIFEST_PATH = CHROMA_DIR / "index_manifest.json"
MAX_DISTANCE = float(os.getenv("RAG_MAX_DISTANCE") or "1.5")
if not 0 <= MAX_DISTANCE <= 4:
    raise ValueError("RAG_MAX_DISTANCE must be between 0 and 4 for normalized embeddings")
isDebugging = os.getenv("RAG_DEBUG", "false").lower() in {"1", "true", "yes"}
logger = logging.getLogger("uvicorn.error.rag")


def readManifest() -> dict | None:
    """Read the description of the current index.

    Returns:
        The manifest, or None when there is no usable index yet.
    """
    try:
        return json.loads(MANIFEST_PATH.read_text())
    except (OSError, json.JSONDecodeError):
        return None


def createChunkId(chunk: Document, position: int) -> str:
    """Create a stable ID for a piece of a document.

    Args:
        chunk: The piece.
        position: Its position among all pieces.

    Returns:
        A hash of its origin and text.
    """
    origin = f"{chunk.metadata.get('source')}:{chunk.metadata.get('page')}:{position}"
    return hashlib.sha256(f"{origin}:{chunk.page_content}".encode()).hexdigest()


@lru_cache(maxsize=1)
def openVectorStore() -> Chroma:
    """Open the index and rebuild it when the documents or settings changed.

    The old index stays in place if creating the new one fails.

    Returns:
        The searchable store.

    Raises:
        NoFaqDataError: If the collection has no readable documents.
    """
    embeddingModel = os.getenv("OPENAI_EMBEDDING_MODEL") or "text-embedding-3-small"
    manifest = {
        "provider": "Chroma",
        "corpus": createFingerprint(),
        "embedding_model": embeddingModel,
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
    }
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    store = Chroma(
        collection_name=COLLECTION_NAME,
        persist_directory=str(CHROMA_DIR),
        embedding_function=OpenAIEmbeddings(model=embeddingModel),
    )
    saved = readManifest()
    if saved and all(saved.get(key) == value for key, value in manifest.items()):
        return store

    chunks = loadChunks()
    previousIds = (saved or {}).get("chunk_ids") or store.get(include=["metadatas"])["ids"]
    chunkIds = [createChunkId(chunk, position) for position, chunk in enumerate(chunks)]
    store.add_documents(chunks, ids=chunkIds)
    outdatedIds = sorted(set(previousIds) - set(chunkIds))
    if outdatedIds:
        store.delete(ids=outdatedIds)
    MANIFEST_PATH.write_text(json.dumps({**manifest, "chunk_ids": chunkIds}, indent=2))
    return store


def findDocuments(query: str) -> list[Document]:
    """Find the pieces of the FAQ documents closest to a question.

    Args:
        query: The question.

    Returns:
        Up to four pieces within the allowed distance.

    Raises:
        NoFaqDataError: If the collection has no readable documents.
    """
    documents = []
    # Chroma's default metric is squared L2 distance. Smaller is closer.
    for document, distance in openVectorStore().similarity_search_with_score(query, k=4):
        isAccepted = distance <= MAX_DISTANCE
        if isDebugging:
            source = Path(document.metadata.get("source", "unknown")).name
            logger.info("source=%r chunk=%s distance=%.4f accepted=%s", source, document.id, distance, isAccepted)
        if isAccepted:
            documents.append(document)
    return documents


def buildIndex() -> None:
    """Build the index from the command line and report its size.

    Raises:
        NoFaqDataError: If the collection has no readable documents.
    """
    openVectorStore()
    count = len((readManifest() or {}).get("chunk_ids", []))
    print(f"Indexed {count} chunks in the collection {COLLECTION_NAME}.")


if __name__ == "__main__":
    buildIndex()
