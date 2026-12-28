"""DOCX extractor using python-docx, preserving headings, lists, code, and tables in order."""

from __future__ import annotations

import io
import re
from typing import Any

from app.ingestion.chunker import Block
from app.ingestion.extractors import (
    DocumentParseError,
    ParsedDocument,
    format_markdown_table,
)

_HEADING_STYLE_RE = re.compile(r"^heading\s+(\d+)$", re.IGNORECASE)
_CODE_STYLE_HINTS = ("code", "verbatim", "preformatted", "source")
_MONO_FONT_HINTS = ("mono", "courier", "consolas", "menlo", "code", "fixed")
_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_WRAPPER_TAGS = frozenset(
    f"{_W_NS}{name}" for name in ("sdt", "sdtContent", "customXml", "smartTag", "ins", "moveTo")
)


def extract_docx(file_content: bytes) -> ParsedDocument:
    """Parse DOCX bytes into a ``ParsedDocument`` (with ``page=None``)."""
    try:
        from docx import Document
        from docx.table import Table
        from docx.text.paragraph import Paragraph
    except ImportError as exc:
        raise DocumentParseError("DOCX parser (python-docx) is unavailable") from exc

    try:
        document = Document(io.BytesIO(file_content))
    except Exception as exc:
        raise DocumentParseError("DOCX file is corrupt or could not be opened") from exc

    metadata = _extract_core_properties(document)
    blocks: list[Block] = []
    list_buffer: list[str] = []
    code_buffer: list[str] = []
    numbered_counter = 0

    def flush_list() -> None:
        nonlocal list_buffer, numbered_counter
        if list_buffer:
            blocks.append(
                Block(kind="list", text="\n".join(list_buffer), level=None, page=None)
            )
            list_buffer = []
        numbered_counter = 0

    def flush_code() -> None:
        nonlocal code_buffer
        if code_buffer:
            blocks.append(
                Block(kind="code", text="\n".join(code_buffer), level=None, page=None)
            )
            code_buffer = []

    for child in _iter_body_elements(document.element.body):
        if child.tag == f"{_W_NS}p":
            paragraph = Paragraph(child, document)
            raw_text = _element_text(child)
            text = raw_text.strip()
            if not text:
                if code_buffer:
                    code_buffer.append("")
                continue

            style_name = (paragraph.style.name if paragraph.style and paragraph.style.name else "").strip()
            style_lower = style_name.lower()

            heading_level = _detect_heading_level(style_name, paragraph)
            if heading_level is not None:
                flush_list()
                flush_code()
                blocks.append(
                    Block(
                        kind="heading",
                        text=" ".join(text.split()),
                        level=heading_level,
                        page=None,
                    )
                )
                continue

            if _is_code_paragraph(style_lower, paragraph):
                flush_list()
                code_buffer.append(raw_text.rstrip())
                continue

            list_kind = _detect_list_kind(style_lower, child)
            if list_kind is not None:
                flush_code()
                if list_kind == "ordered":
                    numbered_counter += 1
                    list_buffer.append(f"{numbered_counter}. {text}")
                else:
                    numbered_counter = 0
                    list_buffer.append(f"- {text}")
                continue

            flush_list()
            flush_code()
            blocks.append(Block(kind="paragraph", text=text, level=None, page=None))

        elif child.tag == f"{_W_NS}tbl":
            flush_list()
            flush_code()
            table = Table(child, document)
            rows = _extract_table_rows(table)
            markdown = format_markdown_table(rows)
            if markdown:
                blocks.append(Block(kind="table", text=markdown, level=None, page=None))

    flush_list()
    # Trim trailing blank lines from any open code buffer.
    while code_buffer and not code_buffer[-1].strip():
        code_buffer.pop()
    flush_code()

    return ParsedDocument(
        blocks=blocks,
        metadata=metadata,
        page_count=None,
        source_format="docx",
    )


def _iter_body_elements(element: Any):
    """Yield paragraphs and tables in order, including those inside content controls."""
    for child in element.iterchildren():
        if child.tag in (f"{_W_NS}p", f"{_W_NS}tbl"):
            yield child
        elif child.tag in _WRAPPER_TAGS:
            yield from _iter_body_elements(child)


def _element_text(element: Any) -> str:
    """Visible text of a paragraph, including tracked insertions, controls and text boxes.

    ``python-docx``'s ``Paragraph.text`` silently skips those, which both loses content
    and hides it from trust screening. ``mc:Fallback`` duplicates text boxes, so skip it.
    """
    parts: list[str] = []
    stack = [element]
    while stack:
        node = stack.pop()
        if node.tag == _MC_FALLBACK:
            continue
        if node.tag == f"{_W_NS}t":
            parts.append(node.text or "")
        elif node.tag == f"{_W_NS}tab":
            # <w:tab> inside <w:tabs> is a tab-stop definition, not a character.
            if node.getparent() is not None and node.getparent().tag == f"{_W_NS}r":
                parts.append("\t")
        elif node.tag in (f"{_W_NS}br", f"{_W_NS}cr"):
            parts.append("\n")
        elif node.tag == f"{_W_NS}p" and parts:
            parts.append("\n")
        stack.extend(reversed(list(node)))
    return "".join(parts)


def _extract_core_properties(document: Any) -> dict[str, Any]:
    props = document.core_properties
    metadata: dict[str, Any] = {}
    for key in (
        "title",
        "subject",
        "author",
        "keywords",
        "comments",
        "last_modified_by",
        "created",
        "modified",
    ):
        value = getattr(props, key, None)
        if value is not None:
            rendered = value.isoformat() if hasattr(value, "isoformat") else str(value).strip()
            if rendered:
                metadata[key] = rendered
    return metadata


def _detect_heading_level(style_name: str, paragraph: Any) -> int | None:
    if style_name.lower() == "title":
        return 1
    match = _HEADING_STYLE_RE.match(style_name)
    if match:
        return max(1, min(int(match.group(1)), 9))

    # Fall back to explicit OOXML outlineLvl if present on paragraph properties.
    p_pr = paragraph._p.pPr
    if p_pr is not None:
        outline = p_pr.find(f"{_W_NS}outlineLvl")
        if outline is not None:
            raw_val = outline.get(f"{_W_NS}val")
            if raw_val is not None and raw_val.isdigit():
                level = int(raw_val) + 1
                if 1 <= level <= 6:
                    return level
    return None


def _is_code_paragraph(style_lower: str, paragraph: Any) -> bool:
    if any(hint in style_lower for hint in _CODE_STYLE_HINTS):
        return True
    runs = [run for run in paragraph.runs if run.text and run.text.strip()]
    if not runs:
        return False
    mono_count = sum(
        1
        for run in runs
        if run.font and run.font.name and any(h in run.font.name.lower() for h in _MONO_FONT_HINTS)
    )
    return mono_count == len(runs)


def _detect_list_kind(style_lower: str, element: Any) -> str | None:
    if "list number" in style_lower:
        return "ordered"
    if "list bullet" in style_lower or "list paragraph" in style_lower:
        return "bullet"
    p_pr = element.find(f"{_W_NS}pPr")
    if p_pr is not None and p_pr.find(f"{_W_NS}numPr") is not None:
        return "bullet"
    return None


def _extract_table_rows(table: Any) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.rows:
        seen_tcs: set[int] = set()
        cells: list[str] = []
        for cell in row.cells:
            tc_id = id(cell._tc)
            if tc_id in seen_tcs:
                # Preserve column count without duplicating horizontally merged text.
                cells.append("")
            else:
                seen_tcs.add(tc_id)
                cells.append(_element_text(cell._tc))
        rows.append(cells)
    return rows
