"""Shared schema and formatting helpers for document extractors."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Sequence

from app.ingestion.chunker import Block


class DocumentParseError(ValueError):
    """Raised when a document cannot be parsed or has an unsupported format."""


# Resource ceilings: a few KB of hostile input must not exhaust the worker.
MAX_PDF_PAGES = 2_000
MAX_TABLE_CELLS = 500_000


def check_table_budget(row_count: int, column_count: int, used: int = 0) -> int:
    """Return the running cell total, rejecting tables that would be too large."""
    total = used + row_count * column_count
    if total > MAX_TABLE_CELLS:
        raise DocumentParseError(
            f"Spreadsheet exceeds the {MAX_TABLE_CELLS:,}-cell processing limit"
        )
    return total


@dataclass(frozen=True)
class ParsedDocument:
    """Unified output schema returned by every format-specific extractor."""

    blocks: list[Block]
    metadata: dict[str, Any] = field(default_factory=dict)
    page_count: int | None = None
    source_format: str = ""

    @property
    def extracted_text(self) -> str:
        """Render extracted blocks into a readable text/Markdown representation."""
        rendered: list[str] = []
        for block in self.blocks:
            text = block.text.strip()
            if not text:
                continue
            if block.kind == "heading":
                level = max(1, min(block.level or 1, 6))
                rendered.append(f"{'#' * level} {text}")
            else:
                rendered.append(text)
        return "\n\n".join(rendered)


def escape_markdown_cell(value: Any) -> str:
    """Escape a cell value so it stays on a single valid Markdown table line."""
    if value is None:
        return ""
    text = str(value)
    # Collapse line breaks so every table row occupies a single line.
    text = " ".join(text.replace("\r\n", "\n").replace("\r", "\n").split())
    if not text:
        return ""
    # Escape backslashes before pipes to match Markdown row parsing.
    return text.replace("\\", "\\\\").replace("|", "\\|")


def format_markdown_table(rows: Sequence[Sequence[Any]]) -> str:
    """Format a 2D sequence of cell values as a GFM Markdown table.

    The first row is treated as the table header. Empty rows are dropped.
    Returns an empty string when there are no non-empty rows.
    """
    normalized_rows: list[list[str]] = []
    for row in rows:
        escaped = [escape_markdown_cell(cell) for cell in row]
        if any(cell for cell in escaped):
            normalized_rows.append(escaped)

    if not normalized_rows:
        return ""

    col_count = max(len(row) for row in normalized_rows)
    if col_count == 0:
        return ""

    padded = [row + [""] * (col_count - len(row)) for row in normalized_rows]
    header = "| " + " | ".join(padded[0]) + " |"
    separator = "| " + " | ".join(["---"] * col_count) + " |"
    body = ["| " + " | ".join(row) + " |" for row in padded[1:]]
    return "\n".join([header, separator, *body])


__all__ = [
    "DocumentParseError",
    "ParsedDocument",
    "escape_markdown_cell",
    "format_markdown_table",
]
