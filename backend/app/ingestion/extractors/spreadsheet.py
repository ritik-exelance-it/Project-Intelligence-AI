"""Spreadsheet extractor for XLSX, XLS, and CSV preserving sheet headings and tables."""

from __future__ import annotations

import csv
import io
from typing import Any

from app.ingestion.chunker import Block
from app.ingestion.extractors import (
    DocumentParseError,
    ParsedDocument,
    check_table_budget,
    format_markdown_table,
)
from app.ingestion.extractors.text import decode_text_bytes


def extract_spreadsheet(file_content: bytes, extension: str = ".xlsx") -> ParsedDocument:
    """Parse ``.xlsx``, ``.xls``, or ``.csv`` bytes into a ``ParsedDocument``."""
    ext = extension.lower()
    if not ext.startswith("."):
        ext = f".{ext}"

    if ext == ".csv":
        return _extract_csv(file_content)
    if ext == ".xlsx":
        return _extract_xlsx(file_content)
    if ext == ".xls":
        return _extract_xls(file_content)

    raise DocumentParseError(f"Unsupported spreadsheet extension: '{ext}'")


def _trim_empty_edges(rows: list[list[Any]]) -> list[list[Any]]:
    trimmed = [list(row) for row in rows]
    while trimmed and all(cell is None or str(cell).strip() == "" for cell in trimmed[-1]):
        trimmed.pop()
    if not trimmed:
        return []

    max_used_col = 0
    for row in trimmed:
        for idx in range(len(row) - 1, -1, -1):
            if row[idx] is not None and str(row[idx]).strip() != "":
                max_used_col = max(max_used_col, idx + 1)
                break
    if max_used_col == 0:
        return []
    return [row[:max_used_col] for row in trimmed]


def _extract_xlsx(file_content: bytes) -> ParsedDocument:
    try:
        import openpyxl
    except ImportError as exc:
        raise DocumentParseError("XLSX parser (openpyxl) is unavailable") from exc

    workbook = None
    try:
        workbook = openpyxl.load_workbook(
            io.BytesIO(file_content),
            read_only=True,
            data_only=True,
        )
    except Exception as exc:
        raise DocumentParseError("XLSX file is corrupt or could not be opened") from exc

    try:
        metadata = _extract_workbook_properties(workbook)
        blocks: list[Block] = []
        sheets_info: list[dict[str, Any]] = []

        cells_used = 0
        for sheet_name in workbook.sheetnames:
            sheet = workbook[sheet_name]
            raw_rows, cells_used = _read_sheet_rows(sheet, cells_used)
            rows = _trim_empty_edges(raw_rows)
            if not rows:
                sheets_info.append({"name": sheet_name, "row_count": 0, "column_count": 0})
                continue

            markdown = format_markdown_table(rows)
            if not markdown:
                sheets_info.append({"name": sheet_name, "row_count": 0, "column_count": 0})
                continue

            blocks.append(Block(kind="heading", text=sheet_name, level=1, page=None))
            blocks.append(Block(kind="table", text=markdown, level=None, page=None))
            sheets_info.append(
                {
                    "name": sheet_name,
                    "row_count": len(rows),
                    "column_count": max(len(row) for row in rows),
                }
            )

        metadata["sheet_count"] = len(workbook.sheetnames)
        metadata["sheets"] = sheets_info
        return ParsedDocument(
            blocks=blocks,
            metadata=metadata,
            page_count=None,
            source_format="xlsx",
        )
    finally:
        if workbook is not None:
            workbook.close()


def _read_sheet_rows(sheet: Any, cells_used: int) -> tuple[list[list[Any]], int]:
    """Read only populated rows, ignoring the file's (untrusted) declared dimensions."""
    if hasattr(sheet, "reset_dimensions"):  # chart sheets have no rows
        sheet.reset_dimensions()
    rows: list[list[Any]] = []
    width = 0
    for row in getattr(sheet, "iter_rows", lambda **_: [])(values_only=True):
        values = list(row)
        while values and values[-1] in (None, ""):
            values.pop()
        if not values:
            continue
        rows.append(values)
        width = max(width, len(values))
        check_table_budget(len(rows), width, cells_used)
    return rows, check_table_budget(len(rows), width, cells_used)


def _extract_workbook_properties(workbook: Any) -> dict[str, Any]:
    props = getattr(workbook, "properties", None)
    if props is None:
        return {}
    metadata: dict[str, Any] = {}
    for key in ("title", "subject", "creator", "keywords", "description", "created", "modified"):
        value = getattr(props, key, None)
        if value is not None:
            rendered = value.isoformat() if hasattr(value, "isoformat") else str(value).strip()
            if rendered:
                metadata[key] = rendered
    return metadata


def _extract_csv(file_content: bytes) -> ParsedDocument:
    decoded = decode_text_bytes(file_content)
    if not decoded.strip():
        return ParsedDocument(
            blocks=[],
            metadata={"row_count": 0, "column_count": 0},
            page_count=None,
            source_format="csv",
        )

    header = decoded.lstrip().split("\n", 1)[0]
    delimiter = max(",;\t|", key=header.count) if any(d in header for d in ",;\t|") else ","
    raw_rows: list[list[Any]] = []
    width = 0
    try:
        for row in csv.reader(io.StringIO(decoded), delimiter=delimiter):
            raw_rows.append(row)
            width = max(width, len(row))
            check_table_budget(len(raw_rows), width)
    except csv.Error as exc:
        raise DocumentParseError("CSV file is malformed or has an oversized field") from exc
    rows = _trim_empty_edges(raw_rows)
    if not rows:
        return ParsedDocument(
            blocks=[],
            metadata={"row_count": 0, "column_count": 0},
            page_count=None,
            source_format="csv",
        )

    markdown = format_markdown_table(rows)
    blocks = (
        [Block(kind="table", text=markdown, level=None, page=None)]
        if markdown
        else []
    )
    metadata = {
        "row_count": len(rows),
        "column_count": max(len(row) for row in rows),
    }
    return ParsedDocument(
        blocks=blocks,
        metadata=metadata,
        page_count=None,
        source_format="csv",
    )


def _extract_xls(file_content: bytes) -> ParsedDocument:
    try:
        import pandas as pd
    except ImportError as exc:
        raise DocumentParseError("XLS parser (pandas) is unavailable") from exc

    try:
        sheets = pd.read_excel(io.BytesIO(file_content), sheet_name=None, header=None, engine="xlrd")
    except ImportError as exc:
        raise DocumentParseError(
            "XLS parsing requires the optional 'xlrd' package"
        ) from exc
    except Exception as exc:
        raise DocumentParseError("XLS file is corrupt or could not be opened") from exc

    blocks: list[Block] = []
    sheets_info: list[dict[str, Any]] = []
    cells_used = 0
    for sheet_name, df in sheets.items():
        cells_used = check_table_budget(df.shape[0], df.shape[1], cells_used)
        clean_df = df.where(df.notna(), None)
        rows = _trim_empty_edges(clean_df.values.tolist())
        if not rows:
            sheets_info.append({"name": str(sheet_name), "row_count": 0, "column_count": 0})
            continue
        markdown = format_markdown_table(rows)
        if not markdown:
            sheets_info.append({"name": str(sheet_name), "row_count": 0, "column_count": 0})
            continue
        blocks.append(Block(kind="heading", text=str(sheet_name), level=1, page=None))
        blocks.append(Block(kind="table", text=markdown, level=None, page=None))
        sheets_info.append(
            {
                "name": str(sheet_name),
                "row_count": len(rows),
                "column_count": max(len(row) for row in rows),
            }
        )

    return ParsedDocument(
        blocks=blocks,
        metadata={"sheet_count": len(sheets), "sheets": sheets_info},
        page_count=None,
        source_format="xls",
    )
