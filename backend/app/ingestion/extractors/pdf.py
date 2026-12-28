"""PDF extractor using PyMuPDF, preserving pages, headings, lists, code, and tables."""

from __future__ import annotations

from collections import Counter
import re
from typing import Any

from app.ingestion.chunker import Block
from app.ingestion.extractors import (
    MAX_PDF_PAGES,
    DocumentParseError,
    ParsedDocument,
    format_markdown_table,
)

_BULLET_LINE_RE = re.compile(r"^[ \t]*[\u2022\u25aa\u25e6\u2023\u2043\-*+][ \t]+")
_ORDERED_LINE_RE = re.compile(r"^[ \t]*\d+[.)][ \t]+")
_MONO_FONT_HINTS = ("mono", "courier", "consolas", "menlo", "code", "fixed", "sourcecode")
_TABLE_OVERLAP_THRESHOLD = 0.5


def extract_pdf(file_content: bytes) -> ParsedDocument:
    """Parse PDF bytes into a ``ParsedDocument`` with 1-indexed page numbers."""
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError as exc:
            raise DocumentParseError("PDF parser (PyMuPDF) is unavailable") from exc

    document = None
    try:
        document = fitz.open(stream=file_content, filetype="pdf")
    except Exception as exc:
        raise DocumentParseError("PDF file is corrupt or could not be opened") from exc

    try:
        if document.is_encrypted:
            raise DocumentParseError("Encrypted PDF files are not supported")

        page_count = len(document)
        if page_count > MAX_PDF_PAGES:
            raise DocumentParseError(f"PDF exceeds the {MAX_PDF_PAGES}-page processing limit")
        metadata: dict[str, Any] = {}
        if document.metadata:
            for key, value in document.metadata.items():
                if value is not None and str(value).strip():
                    metadata[key] = str(value).strip()

        if page_count == 0:
            return ParsedDocument(
                blocks=[],
                metadata=metadata,
                page_count=0,
                source_format="pdf",
            )

        body_size = _estimate_body_font_size(document)
        heading_size_levels = _compute_heading_levels(document, body_size)

        blocks: list[Block] = []
        for page_index, page in enumerate(document):
            page_number = page_index + 1
            page_items: list[tuple[float, float, Block]] = []

            table_rects: list[Any] = []
            try:
                finder = page.find_tables()
                found_tables = getattr(finder, "tables", None) or []
            except Exception:
                found_tables = []

            for table in found_tables:
                try:
                    raw_rows = table.extract()
                except Exception:
                    continue
                if not raw_rows:
                    continue
                markdown = format_markdown_table(raw_rows)
                if not markdown:
                    continue
                rect = fitz.Rect(table.bbox)
                table_rects.append(rect)
                page_items.append(
                    (
                        rect.y0,
                        rect.x0,
                        Block(kind="table", text=markdown, level=None, page=page_number),
                    )
                )

            try:
                text_dict = page.get_text("dict")
            except Exception as exc:
                raise DocumentParseError(
                    f"Failed to extract text from PDF page {page_number}"
                ) from exc

            for raw_block in text_dict.get("blocks", []):
                if raw_block.get("type") != 0:
                    continue
                bbox = raw_block.get("bbox")
                if bbox and table_rects:
                    block_rect = fitz.Rect(bbox)
                    if _is_inside_any_rect(block_rect, table_rects):
                        continue

                extracted = _classify_text_block(
                    raw_block,
                    page_number=page_number,
                    body_size=body_size,
                    heading_size_levels=heading_size_levels,
                )
                if extracted is None:
                    continue
                y0 = float(bbox[1]) if bbox else 0.0
                x0 = float(bbox[0]) if bbox else 0.0
                page_items.append((y0, x0, extracted))

            page_items.sort(key=lambda item: (round(item[0], 1), round(item[1], 1)))
            blocks.extend(block for _, _, block in page_items)

        return ParsedDocument(
            blocks=blocks,
            metadata=metadata,
            page_count=page_count,
            source_format="pdf",
        )
    finally:
        if document is not None:
            document.close()


def _is_inside_any_rect(block_rect: Any, table_rects: list[Any]) -> bool:
    block_area = max(block_rect.get_area(), 1e-6)
    for table_rect in table_rects:
        intersection = block_rect & table_rect
        if not intersection.is_empty:
            if intersection.get_area() / block_area >= _TABLE_OVERLAP_THRESHOLD:
                return True
    return False


def _iter_spans(raw_block: dict[str, Any]):
    for line in raw_block.get("lines", []):
        for span in line.get("spans", []):
            text = span.get("text", "")
            if text and text.strip():
                yield span


def _is_monospace_span(span: dict[str, Any]) -> bool:
    flags = int(span.get("flags", 0))
    if flags & 8:
        return True
    font_name = str(span.get("font", "")).lower()
    return any(hint in font_name for hint in _MONO_FONT_HINTS)


def _is_bold_span(span: dict[str, Any]) -> bool:
    flags = int(span.get("flags", 0))
    if flags & 16:
        return True
    font_name = str(span.get("font", "")).lower()
    return "bold" in font_name or "black" in font_name or "semibold" in font_name


def _estimate_body_font_size(document: Any) -> float:
    size_weights: Counter[float] = Counter()
    for page in document:
        try:
            text_dict = page.get_text("dict")
        except Exception:
            continue
        for raw_block in text_dict.get("blocks", []):
            if raw_block.get("type") != 0:
                continue
            for span in _iter_spans(raw_block):
                size = round(float(span.get("size", 11.0)), 1)
                size_weights[size] += len(span.get("text", "").strip())

    if not size_weights:
        return 11.0
    return size_weights.most_common(1)[0][0]


def _compute_heading_levels(document: Any, body_size: float) -> dict[float, int]:
    candidate_sizes: set[float] = set()
    threshold = body_size * 1.15
    for page in document:
        try:
            text_dict = page.get_text("dict")
        except Exception:
            continue
        for raw_block in text_dict.get("blocks", []):
            if raw_block.get("type") != 0:
                continue
            lines = _extract_lines(raw_block)
            if not lines or len(lines) > 3:
                continue
            joined = " ".join(lines).strip()
            if not joined or len(joined) > 200:
                continue
            dom_size, _, _ = _dominant_style(raw_block)
            if dom_size >= threshold:
                candidate_sizes.add(dom_size)

    sorted_sizes = sorted(candidate_sizes, reverse=True)
    return {size: min(index + 1, 6) for index, size in enumerate(sorted_sizes)}


def _extract_lines(raw_block: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for line in raw_block.get("lines", []):
        text = "".join(span.get("text", "") for span in line.get("spans", []))
        stripped = text.strip()
        if stripped:
            lines.append(stripped)
    return lines


def _dominant_style(raw_block: dict[str, Any]) -> tuple[float, bool, bool]:
    size_weights: Counter[float] = Counter()
    total_chars = 0
    bold_chars = 0
    mono_chars = 0
    for span in _iter_spans(raw_block):
        char_count = len(span.get("text", "").strip())
        size = round(float(span.get("size", 11.0)), 1)
        size_weights[size] += char_count
        total_chars += char_count
        if _is_bold_span(span):
            bold_chars += char_count
        if _is_monospace_span(span):
            mono_chars += char_count

    if total_chars == 0:
        return 11.0, False, False
    dom_size = size_weights.most_common(1)[0][0]
    is_bold = (bold_chars / total_chars) >= 0.7
    is_mono = (mono_chars / total_chars) >= 0.7
    return dom_size, is_bold, is_mono


def _classify_text_block(
    raw_block: dict[str, Any],
    *,
    page_number: int,
    body_size: float,
    heading_size_levels: dict[float, int],
) -> Block | None:
    lines = _extract_lines(raw_block)
    if not lines:
        return None

    dom_size, is_bold, is_mono = _dominant_style(raw_block)
    joined_single_line = " ".join(lines).strip()

    # Heading by larger font size.
    if dom_size in heading_size_levels and len(lines) <= 3 and len(joined_single_line) <= 200:
        return Block(
            kind="heading",
            text=joined_single_line,
            level=heading_size_levels[dom_size],
            page=page_number,
        )

    # Monospace blocks become code blocks.
    if is_mono:
        return Block(
            kind="code",
            text="\n".join(lines),
            level=None,
            page=page_number,
        )

    # Short bold standalone line without sentence-ending punctuation acts as a subheading.
    if (
        is_bold
        and dom_size >= body_size
        and len(lines) <= 2
        and len(joined_single_line) <= 120
        and not joined_single_line.endswith((".", ",", ";", ":"))
        and not _BULLET_LINE_RE.match(lines[0])
        and not _ORDERED_LINE_RE.match(lines[0])
    ):
        level = min((max(heading_size_levels.values()) + 1) if heading_size_levels else 2, 6)
        return Block(
            kind="heading",
            text=joined_single_line,
            level=level,
            page=page_number,
        )

    # Bullet or ordered list block.
    if all(_BULLET_LINE_RE.match(line) or _ORDERED_LINE_RE.match(line) for line in lines):
        normalized = [
            _BULLET_LINE_RE.sub("- ", line, count=1) if _BULLET_LINE_RE.match(line) else line
            for line in lines
        ]
        return Block(
            kind="list",
            text="\n".join(normalized),
            level=None,
            page=page_number,
        )

    # Mixed block containing list items.
    list_line_count = sum(
        1 for line in lines if _BULLET_LINE_RE.match(line) or _ORDERED_LINE_RE.match(line)
    )
    if list_line_count >= 2 and list_line_count / len(lines) >= 0.5:
        normalized = [
            _BULLET_LINE_RE.sub("- ", line, count=1) if _BULLET_LINE_RE.match(line) else line
            for line in lines
        ]
        return Block(
            kind="list",
            text="\n".join(normalized),
            level=None,
            page=page_number,
        )

    return Block(
        kind="paragraph",
        text=joined_single_line,
        level=None,
        page=page_number,
    )
