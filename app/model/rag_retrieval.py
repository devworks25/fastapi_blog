import hashlib
import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from langchain_core.documents import Document
from langchain_core.tools import tool
from langchain_core.vectorstores import VectorStore
from langchain_openai import OpenAIEmbeddings

from .rag_ingestion import (
    CHUNK_OVERLAP,
    CHUNK_SIZE,
    COLLECTION_NAME,
    get_document_fingerprint,
    load_and_chunk_documents,
)
from .chroma import ChromaDatabase
from .vector_database import VectorDatabase


logger = logging.getLogger("uvicorn.error.rag")
RAG_DEBUG = os.getenv("RAG_DEBUG", "false").lower() in {"1", "true", "yes"}
MAX_DISTANCE = float(os.getenv("RAG_MAX_DISTANCE", "1.5"))
if not 0 <= MAX_DISTANCE <= 4:
    raise ValueError("RAG_MAX_DISTANCE must be between 0 and 4 for normalized embeddings")


def get_database() -> VectorDatabase:
    return ChromaDatabase()


@lru_cache(maxsize=1)
def get_vector_store() -> VectorStore:
    database = get_database()
    embedding_model = os.getenv("OPENAI_EMBEDDING_MODEL", "text-embedding-3-small")
    index_manifest = {
        "provider": database.name,
        "corpus": get_document_fingerprint(),
        "embedding_model": embedding_model,
        "chunk_size": CHUNK_SIZE,
        "chunk_overlap": CHUNK_OVERLAP,
    }
    manifest_path = database.get_manifest_path()
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    vector_store = database.connect(OpenAIEmbeddings(model=embedding_model))

    try:
        saved_manifest = json.loads(manifest_path.read_text())
    except (OSError, json.JSONDecodeError):
        saved_manifest = None

    if saved_manifest and all(
        saved_manifest.get(key) == value for key, value in index_manifest.items()
    ):
        return vector_store

    chunks = load_and_chunk_documents()
    existing_ids = saved_manifest.get("chunk_ids", []) if saved_manifest else []
    if not existing_ids:
        existing_ids = database.get_existing_ids(vector_store)

    chunk_ids = [
        hashlib.sha256(
            f"{chunk.metadata.get('source')}:{chunk.metadata.get('page')}:{index}:{chunk.page_content}".encode()
        ).hexdigest()
        for index, chunk in enumerate(chunks)
    ]
    # Chroma upserts by ID. Preserve the previous index if embedding fails.
    database.add_documents(vector_store, chunks, chunk_ids)
    database.delete_documents(vector_store, sorted(set(existing_ids) - set(chunk_ids)))
    manifest_path.write_text(json.dumps({**index_manifest, "chunk_ids": chunk_ids}, indent=2))
    return vector_store


def retrieve_documents(query: str) -> list[Document]:
    # Chroma's default metric is squared L2 distance. Smaller is closer.
    matches = get_vector_store().similarity_search_with_score(query, k=4)
    documents = []
    for document, distance in matches:
        accepted = distance <= MAX_DISTANCE
        if RAG_DEBUG:
            logger.info(
                "collection=%s source=%r chunk=%s distance=%.4f accepted=%s",
                COLLECTION_NAME, Path(document.metadata.get("source", "unknown")).name,
                document.id, distance, accepted,
            )
        if accepted:
            documents.append(document)
    return documents


def source_info(document: Document) -> dict:
    page = document.metadata.get("page")
    return {
        "filename": Path(document.metadata.get("source", "unknown")).name,
        "page": page + 1 if isinstance(page, int) else None,
    }


@tool(response_format="content_and_artifact")
def search_faq(query: str) -> tuple[str, list[dict]]:
    """Find company policy evidence. An empty list means no matching evidence."""
    documents = retrieve_documents(query)
    sources = [source_info(doc) for doc in documents]
    excerpts = [
        {**source, "text": doc.page_content}
        for source, doc in zip(sources, documents)
    ]
    return json.dumps(excerpts, ensure_ascii=False), sources


def main() -> None:
    database = get_database()
    get_vector_store()
    manifest = json.loads(database.get_manifest_path().read_text())
    chunk_count = len(manifest.get("chunk_ids", []))
    print(f"RAG ingestion complete: {chunk_count} chunks stored in {database.name} ({COLLECTION_NAME}).")


if __name__ == "__main__":
    main()
