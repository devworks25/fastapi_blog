"""Makes the policy documents searchable for the chat assistant."""

import hashlib
import json
from functools import lru_cache

from langchain_chroma import Chroma
from langchain_core.documents import Document

from app.core.config import getSettings
from app.rag.document_reader import COLLECTION_NAME, NoFaqDataError, listDocumentFiles, loadFile
from app.rag.vector_store import CHROMA_DIR, CHUNK_OVERLAP, CHUNK_SIZE, openStore, searchStore, splitDocuments

MANIFEST_PATH = CHROMA_DIR / "index_manifest.json"


def loadChunks() -> list[Document]:
    """Read every document and split it into overlapping pieces.

    Returns:
        The pieces.

    Raises:
        NoFaqDataError: If a file can't be read or there is no text at all.
    """
    documents: list[Document] = []
    for path in listDocumentFiles():
        try:
            documents.extend(loadFile(path))
        except Exception as error:
            raise NoFaqDataError(f"Could not read {path.name}: {error}") from error
    chunks = splitDocuments(documents)
    if not chunks:
        raise NoFaqDataError("No readable text found in this collection.")
    return chunks


def createFingerprint() -> str:
    """Summarize the documents, to notice when any of them changes.

    Returns:
        A hash of all file names and contents.

    Raises:
        NoFaqDataError: If the collection has no supported files.
    """
    fingerprint = hashlib.sha256()
    for path in listDocumentFiles():
        fingerprint.update(path.name.encode())
        fingerprint.update(path.read_bytes())
    return fingerprint.hexdigest()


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
    store = openStore(COLLECTION_NAME)
    # The manifest is a small file that says what the index was built from.
    newManifest = {
        "provider": "Chroma",
        "corpus": createFingerprint(),
        "embedding_model": getSettings().openai_embedding_model,
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
    }
    savedManifest = readManifest() or {}
    savedChunkIds = savedManifest.pop("chunk_ids", None)
    if savedManifest == newManifest:
        return store

    if savedChunkIds is None:
        savedChunkIds = store.get(include=["metadatas"])["ids"]
    chunks = loadChunks()
    chunkIds = [createChunkId(chunk, position) for position, chunk in enumerate(chunks)]
    store.add_documents(chunks, ids=chunkIds)
    outdatedIds = [chunkId for chunkId in savedChunkIds if chunkId not in chunkIds]
    if outdatedIds:
        store.delete(ids=outdatedIds)
    newManifest["chunk_ids"] = chunkIds
    MANIFEST_PATH.write_text(json.dumps(newManifest, indent=2))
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
    return searchStore(openVectorStore(), query)


def buildIndex() -> None:
    """Build the index from the command line and report its size.

    Raises:
        NoFaqDataError: If the collection has no readable documents.
    """
    openVectorStore()
    manifest = readManifest()
    print(f"Indexed {len(manifest['chunk_ids'])} chunks in the collection {COLLECTION_NAME}.")


if __name__ == "__main__":
    buildIndex()
