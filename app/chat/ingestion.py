"""Reads the FAQ documents and splits them into pieces."""

import hashlib
import os
import re
from pathlib import Path

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

DATA_ROOT = Path(__file__).resolve().parents[1] / "data"
DEFAULT_COLLECTION = "faq_documents"
COLLECTION_NAME = os.getenv("RAG_COLLECTION") or DEFAULT_COLLECTION
if not re.fullmatch(r"[a-z][a-z0-9_-]{1,61}[a-z0-9]", COLLECTION_NAME):
    raise ValueError("Invalid RAG_COLLECTION. Use 3-63 lowercase letters, digits, hyphens or underscores.")
DATA_DIR = DATA_ROOT if COLLECTION_NAME == DEFAULT_COLLECTION else DATA_ROOT / "collections" / COLLECTION_NAME
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 150
TEXT_EXTENSIONS = {".html", ".json", ".log", ".md", ".rst", ".txt"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | {".csv", ".docx", ".pdf", ".pptx", ".xls", ".xlsx"}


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
    files = sorted(
        path for path in DATA_DIR.iterdir() if path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    if not files:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise NoFaqDataError(f"No documents found in collection {COLLECTION_NAME}. Supported types: {supported}.")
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
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks = splitter.split_documents(documents)
    if not chunks:
        raise NoFaqDataError("No readable text found in this collection.")
    return chunks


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
    lines = [" | ".join(str(value) for value in row if value not in (None, "")) for row in rows]
    text = "\n".join(line for line in lines if line.strip())
    return [Document(page_content=text, metadata={"source": str(path), "sheet": title})] if text else []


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
        documents += buildSheetDocument(path, sheet.title, [list(row) for row in sheet.iter_rows(values_only=True)])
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
        documents += buildSheetDocument(path, sheet.name, [sheet.row_values(index) for index in range(sheet.nrows)])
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
        texts = [shape.text.strip() for shape in slide.shapes if getattr(shape, "has_text_frame", False)]
        text = "\n".join(text for text in texts if text)
        if text:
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
