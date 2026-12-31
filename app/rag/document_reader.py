"""Reads the policy documents: PDF, Word, Excel, PowerPoint and text files."""

from pathlib import Path

from langchain_core.documents import Document

from app.core.config import getSettings

DATA_ROOT = Path(__file__).resolve().parents[1] / "data"
DEFAULT_COLLECTION = "faq_documents"
COLLECTION_NAME = getSettings().rag_collection
DATA_DIR = DATA_ROOT if COLLECTION_NAME == DEFAULT_COLLECTION else DATA_ROOT / "collections" / COLLECTION_NAME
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
