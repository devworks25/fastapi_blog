"""Makes the policy documents searchable for the chat assistant."""

import hashlib
from pathlib import Path

from langchain_core.documents import Document

from app.core.config import getSettings
from app.rag.document_reader import NoFaqDataError, listDocumentFiles, loadFile
from app.rag.vector_store import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    createEmbeddings,
    createTables,
    openConnection,
    searchTable,
    splitDocuments,
)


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
    """Summarize the documents and settings, to notice when any of them changes.

    Returns:
        A hash of the settings and of all file names and contents.

    Raises:
        NoFaqDataError: If the collection has no supported files.
    """
    settings = f"{getSettings().openai_embedding_model} {CHUNK_SIZE} {CHUNK_OVERLAP}"
    fingerprint = hashlib.sha256(settings.encode())
    for path in listDocumentFiles():
        fingerprint.update(path.name.encode())
        fingerprint.update(path.read_bytes())
    return fingerprint.hexdigest()


def updatePolicies() -> int:
    """Embed the policies again if a document or a setting changed.

    The old pieces stay in place if creating the new ones fails.

    Returns:
        The number of pieces in the index.

    Raises:
        NoFaqDataError: If the collection has no readable documents.
    """
    version = createFingerprint()
    with openConnection() as connection:
        # Two first questions at the same time must not save everything twice.
        connection.execute("LOCK TABLE policy_chunks IN SHARE ROW EXCLUSIVE MODE")
        saved = connection.execute("SELECT version FROM policy_chunks").fetchall()
        if saved and saved[0]["version"] == version:
            return len(saved)

        chunks = loadChunks()
        embeddings = createEmbeddings([chunk.page_content for chunk in chunks])
        connection.execute("DELETE FROM policy_chunks")
        for number, chunk in enumerate(chunks):
            fileName = Path(chunk.metadata["source"]).name
            page = chunk.metadata.get("page")
            connection.execute(
                """
                INSERT INTO policy_chunks (chunk_number, file_name, page, content, version, embedding)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                [number, fileName, page, chunk.page_content, version, embeddings[number]],
            )
        return len(chunks)


def findDocuments(query: str) -> list[Document]:
    """Find the pieces of the FAQ documents closest to a question.

    Args:
        query: The question.

    Returns:
        Up to four pieces within the allowed distance.

    Raises:
        NoFaqDataError: If the collection has no readable documents.
    """
    updatePolicies()
    return searchTable("policy_chunks", query)


if __name__ == "__main__":
    createTables()
    print(f"The index of the policies has {updatePolicies()} pieces.")
