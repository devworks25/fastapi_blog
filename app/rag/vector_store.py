"""Stores pieces of text by their meaning in PostgreSQL with pgvector, and finds the closest ones."""

import json
import logging
import sys

import psycopg
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from psycopg.rows import dict_row

from app.core.config import getSettings

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
MAX_DISTANCE = getSettings().rag_max_distance
isDebugging = getSettings().rag_debug
logger = logging.getLogger("uvicorn.error.rag")

# An embedding is a list of numbers that describes the meaning of a text.
CREATE_TABLES = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS policy_chunks (
    chunk_number INTEGER PRIMARY KEY,
    file_name TEXT NOT NULL,
    page INTEGER,
    content TEXT NOT NULL,
    version TEXT NOT NULL,
    embedding VECTOR NOT NULL
);
CREATE TABLE IF NOT EXISTS post_chunks (
    post_id INTEGER NOT NULL,
    chunk_number INTEGER NOT NULL,
    title TEXT NOT NULL,
    author TEXT,
    link TEXT NOT NULL,
    content TEXT NOT NULL,
    version TEXT NOT NULL,
    embedding VECTOR NOT NULL,
    PRIMARY KEY (post_id, chunk_number)
);
"""


def openConnection() -> psycopg.Connection:
    """Connect to the vector database. It is separate from the blog's own database.

    Returns:
        A connection. Used with "with", it saves the changes at the end, or none after an error.
    """
    settings = getSettings()
    return psycopg.connect(
        host=settings.pgvector_host,
        port=settings.pgvector_port,
        dbname=settings.pgvector_db,
        user=settings.pgvector_user,
        password=settings.pgvector_password.get_secret_value(),
        connect_timeout=5,
        row_factory=dict_row,
    )


def createTables() -> None:
    """Create the tables in a new vector database. Existing tables stay as they are."""
    with openConnection() as connection:
        connection.execute(CREATE_TABLES)


def splitDocuments(documents: list[Document]) -> list[Document]:
    """Split texts into overlapping pieces.

    Args:
        documents: The texts.

    Returns:
        The pieces. Each one keeps the metadata of its text.
    """
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    return splitter.split_documents(documents)


def createEmbeddings(texts: list[str]) -> list[str]:
    """Let OpenAI turn texts into embeddings.

    Args:
        texts: The texts.

    Returns:
        One embedding for each text, written as pgvector reads it, such as "[0.1, 0.2]".
    """
    model = OpenAIEmbeddings(model=getSettings().openai_embedding_model)
    return [json.dumps(embedding) for embedding in model.embed_documents(texts)]


def searchTable(tableName: str, question: str) -> list[Document]:
    """Find the pieces in a table closest to a question.

    Args:
        tableName: The table, policy_chunks or post_chunks.
        question: The question.

    Returns:
        Up to four pieces within the allowed distance, the closest first.
    """
    # <-> is pgvector's distance between two embeddings. Smaller is closer.
    query = f"""
        SELECT *, POWER(embedding <-> %s::vector, 2) AS distance
        FROM {tableName}
        ORDER BY distance
        LIMIT 4
    """
    embedding = createEmbeddings([question])[0]
    with openConnection() as connection:
        rows = connection.execute(query, [embedding]).fetchall()

    documents = []
    for row in rows:
        isAccepted = row["distance"] <= MAX_DISTANCE
        if isDebugging:
            source = row.get("title") or row.get("file_name")
            logger.info(
                "source=%r chunk=%s distance=%.4f accepted=%s",
                source,
                row["chunk_number"],
                row["distance"],
                isAccepted,
            )
        if isAccepted:
            del row["embedding"]
            documents.append(Document(page_content=row.pop("content"), metadata=row))
    return documents


def printMatches(question: str) -> None:
    """Search from the command line, to see what the assistant finds for a question.

    Args:
        question: The question in normal words.
    """
    for tableName in ("policy_chunks", "post_chunks"):
        print(f"\n{tableName}")
        for document in searchTable(tableName, question):
            source = document.metadata.get("title") or document.metadata["file_name"]
            text = " ".join(document.page_content.split())
            print(f"{document.metadata['distance']:.2f}  {source}: {text[:100]}")


if __name__ == "__main__":
    printMatches(" ".join(sys.argv[1:]))
