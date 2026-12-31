"""Stores pieces of text by their meaning, and finds the ones closest to a question."""

import logging
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import getSettings
from app.rag.document_reader import DATA_DIR

CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
CHROMA_DIR = DATA_DIR / "chroma_db"
MAX_DISTANCE = getSettings().rag_max_distance
isDebugging = getSettings().rag_debug
logger = logging.getLogger("uvicorn.error.rag")


def splitDocuments(documents: list[Document]) -> list[Document]:
    """Split texts into overlapping pieces.

    Args:
        documents: The texts.

    Returns:
        The pieces. Each one keeps the metadata of its text.
    """
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    return splitter.split_documents(documents)


def openStore(collectionName: str) -> Chroma:
    """Open one searchable store, or create it empty.

    Args:
        collectionName: The store's name inside the index folder.

    Returns:
        The store.
    """
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    return Chroma(
        collection_name=collectionName,
        persist_directory=str(CHROMA_DIR),
        embedding_function=OpenAIEmbeddings(model=getSettings().openai_embedding_model),
    )


def searchStore(store: Chroma, query: str) -> list[Document]:
    """Find the pieces in a store closest to a question.

    Args:
        store: The searchable store.
        query: The question.

    Returns:
        Up to four pieces within the allowed distance.
    """
    documents = []
    # Chroma's default metric is squared L2 distance. Smaller is closer.
    for document, distance in store.similarity_search_with_score(query, k=4):
        isAccepted = distance <= MAX_DISTANCE
        if isDebugging:
            source = document.metadata.get("title") or Path(document.metadata["source"]).name
            logger.info(
                "source=%r chunk=%s distance=%.4f accepted=%s", source, document.id, distance, isAccepted
            )
        if isAccepted:
            documents.append(document)
    return documents
