"""Reads the FAQ documents and makes them searchable."""

import hashlib
import json
import logging
from functools import lru_cache
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import getSettings

DATA_ROOT = Path(__file__).resolve().parents[1] / "data"
DEFAULT_COLLECTION = "faq_documents"
COLLECTION_NAME = getSettings().rag_collection
DATA_DIR = DATA_ROOT if COLLECTION_NAME == DEFAULT_COLLECTION else DATA_ROOT / "collections" / COLLECTION_NAME
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
TEXT_EXTENSIONS = {".html", ".json", ".log", ".md", ".rst", ".txt"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | {".csv", ".docx", ".pdf", ".pptx", ".xls", ".xlsx"}
CHROMA_DIR = DATA_DIR / "chroma_db"
MANIFEST_PATH = CHROMA_DIR / "index_manifest.json"
MAX_DISTANCE = getSettings().rag_max_distance
isDebugging = getSettings().rag_debug
logger = logging.getLogger("uvicorn.error.rag")


class NoFaqDataError(RuntimeError):
    """The chosen collection has no readable documents."""


def listDocumentFiles() -> list[Path]:
    """List the supported files in the chosen collection.

    Returns:
        The files in a stable order, at least one.

    Raises:
        NoFaqDataError: If the folder is missing or has no supported file.
    """
    if not DATA_DIR.is_dir():
        raise NoFaqDataError(f"Missing document directory for collection {COLLECTION_NAME}.")
    files = []
    for path in sorted(DATA_DIR.iterdir()):
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            files.append(path)
    if not files:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise NoFaqDataError(
            f"No documents found in collection {COLLECTION_NAME}. Supported types: {supported}."
        )
    return files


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


def splitDocuments(documents: list[Document]) -> list[Document]:
    """Split texts into overlapping pieces.

    Args:
        documents: The texts.

    Returns:
        The pieces. Each one keeps the metadata of its text.
    """
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    return splitter.split_documents(documents)


def loadFile(path: Path) -> list[Document]:
    """Read one file with the reader for its type.

    Args:
        path: The file.

    Returns:
        One document per page, sheet, slide or row group.
    """
    from langchain_community.document_loaders import CSVLoader, PyPDFLoader, TextLoader

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return PyPDFLoader(str(path)).load()
    if suffix == ".csv":
        return CSVLoader(str(path), encoding="utf-8").load()
    if suffix == ".docx":
        from docx2txt import process as extractText

        text = extractText(str(path))
        return [Document(page_content=text, metadata={"source": str(path)})] if text.strip() else []
    if suffix == ".xlsx":
        return loadWorkbook(path)
    if suffix == ".xls":
        return loadOldWorkbook(path)
    if suffix == ".pptx":
        return loadPresentation(path)
    return TextLoader(str(path), encoding="utf-8").load()


def buildSheetDocument(path: Path, title: str, rows: list[list[object]]) -> list[Document]:
    """Turn the rows of a sheet into one document.

    Args:
        path: The workbook file.
        title: The sheet's name.
        rows: The cell values.

    Returns:
        One document, or an empty list for an empty sheet.
    """
    lines = []
    for row in rows:
        filledCells = [str(cell) for cell in row if cell not in (None, "")]
        line = " | ".join(filledCells)
        if line.strip() != "":
            lines.append(line)
    if not lines:
        return []
    return [Document(page_content="\n".join(lines), metadata={"source": str(path), "sheet": title})]


def loadWorkbook(path: Path) -> list[Document]:
    """Read a modern Excel file.

    Args:
        path: The .xlsx file.

    Returns:
        One document per sheet with content.
    """
    from openpyxl import load_workbook as openWorkbook

    workbook = openWorkbook(path, read_only=True, data_only=True)
    documents = []
    for sheet in workbook.worksheets:
        rows = [list(row) for row in sheet.iter_rows(values_only=True)]
        documents += buildSheetDocument(path, sheet.title, rows)
    workbook.close()
    return documents


def loadOldWorkbook(path: Path) -> list[Document]:
    """Read an old Excel file.

    Args:
        path: The .xls file.

    Returns:
        One document per sheet with content.
    """
    import xlrd

    workbook = xlrd.open_workbook(str(path), on_demand=True)
    documents = []
    for sheet in workbook.sheets():
        rows = [sheet.row_values(rowIndex) for rowIndex in range(sheet.nrows)]
        documents += buildSheetDocument(path, sheet.name, rows)
    workbook.release_resources()
    return documents


def loadPresentation(path: Path) -> list[Document]:
    """Read a PowerPoint file.

    Args:
        path: The .pptx file.

    Returns:
        One document per slide with text.
    """
    from pptx import Presentation

    documents = []
    for index, slide in enumerate(Presentation(str(path)).slides):
        texts = []
        for shape in slide.shapes:
            if shape.has_text_frame and shape.text.strip() != "":
                texts.append(shape.text.strip())
        if texts:
            text = "\n".join(texts)
            documents.append(Document(page_content=text, metadata={"source": str(path), "page": index}))
    return documents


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
