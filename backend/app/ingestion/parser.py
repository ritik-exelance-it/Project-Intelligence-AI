"""Unified multi-format document parser dispatcher."""

from __future__ import annotations

from app.ingestion.chunker import Block, BlockKind
from app.ingestion.extractors import DocumentParseError, ParsedDocument
from app.ingestion.extractors.docx import extract_docx
from app.ingestion.extractors.pdf import extract_pdf
from app.ingestion.extractors.spreadsheet import extract_spreadsheet
from app.ingestion.extractors.text import extract_text

SUPPORTED_EXTENSIONS: frozenset[str] = frozenset(
    {".pdf", ".docx", ".txt", ".md", ".xlsx", ".xls", ".csv"}
)


def _normalize_extension(filename_or_extension: str) -> str:
    value = filename_or_extension.strip()
    if not value:
        return ""
    basename = value.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if basename.startswith(".") and basename.count(".") == 1:
        return basename.lower()
    if "." in basename and not basename.endswith("."):
        return f".{basename.rsplit('.', 1)[-1].lower()}"
    return f".{basename.lower()}"


def parse_document(filename_or_extension: str, file_content: bytes) -> ParsedDocument:
    """Dispatch document bytes to the appropriate extractor and return a ``ParsedDocument``."""
    extension = _normalize_extension(filename_or_extension)
    if extension not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise DocumentParseError(
            f"Unsupported document format '{extension}'. Supported: {allowed}"
        )

    if extension == ".pdf":
        return extract_pdf(file_content)
    if extension == ".docx":
        return extract_docx(file_content)
    if extension in {".txt", ".md"}:
        return extract_text(file_content, extension=extension)
    return extract_spreadsheet(file_content, extension=extension)


__all__ = [
    "Block",
    "BlockKind",
    "DocumentParseError",
    "ParsedDocument",
    "SUPPORTED_EXTENSIONS",
    "parse_document",
]
