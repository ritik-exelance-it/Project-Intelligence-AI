"""Plain text and Markdown extractor preserving headings, lists, code fences, and tables."""

from __future__ import annotations

import codecs
import re

from app.ingestion.chunker import Block
from app.ingestion.extractors import DocumentParseError, ParsedDocument

_ATX_HEADING_RE = re.compile(r"^[ \t]{0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$")
_SETEXT_UNDERLINE_RE = re.compile(r"^[ \t]{0,3}(=+|-+)[ \t]*$")
_FENCE_OPEN_RE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})([^\n]*)$")
_TABLE_SEPARATOR_RE = re.compile(r"^[ \t]*\|?(?:[ \t]*:?-{3,}:?[ \t]*\|)+[ \t]*:?-{3,}:?[ \t]*\|?[ \t]*$")
_SINGLE_COL_SEPARATOR_RE = re.compile(r"^[ \t]*\|[ \t]*:?-{3,}:?[ \t]*\|[ \t]*$")
_LIST_ITEM_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")


def decode_text_bytes(file_content: bytes) -> str:
    """Decode UTF-8/UTF-16/UTF-32 bytes strictly, rejecting binary null characters."""
    if file_content.startswith(codecs.BOM_UTF32_LE) or file_content.startswith(codecs.BOM_UTF32_BE):
        encoding = "utf-32"
    elif file_content.startswith(codecs.BOM_UTF16_LE) or file_content.startswith(codecs.BOM_UTF16_BE):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"

    try:
        decoded = file_content.decode(encoding)
    except UnicodeDecodeError as exc:
        raise DocumentParseError(
            "Text files must use valid UTF-8 or BOM-marked UTF-16/UTF-32"
        ) from exc

    if "\x00" in decoded:
        raise DocumentParseError("Text files must not contain binary null characters")

    return decoded.replace("\r\n", "\n").replace("\r", "\n")


def _is_markdown_table_start(lines: list[str], index: int) -> bool:
    if index + 1 >= len(lines):
        return False
    header = lines[index]
    separator = lines[index + 1]
    if "|" not in header or "|" not in separator:
        return False
    return bool(
        _TABLE_SEPARATOR_RE.match(separator) or _SINGLE_COL_SEPARATOR_RE.match(separator)
    )


def extract_text(file_content: bytes, extension: str = ".txt") -> ParsedDocument:
    """Parse ``.txt`` or ``.md`` bytes into a ``ParsedDocument`` (``page=None``)."""
    ext = extension.lower()
    if not ext.startswith("."):
        ext = f".{ext}"
    is_markdown = ext in {".md", ".markdown"}

    decoded = decode_text_bytes(file_content)
    lines = decoded.split("\n")
    blocks: list[Block] = []
    index = 0
    total = len(lines)

    while index < total:
        line = lines[index]
        if not line.strip():
            index += 1
            continue

        # Fenced code block (``` or ~~~).
        fence_match = _FENCE_OPEN_RE.match(line)
        if fence_match:
            marker = fence_match.group(1)
            char = marker[0]
            min_len = len(marker)
            closing_re = re.compile(rf"^[ \t]{{0,3}}{re.escape(char)}{{{min_len},}}[ \t]*$")
            code_lines = [line]
            index += 1
            while index < total:
                code_lines.append(lines[index])
                if closing_re.match(lines[index]):
                    index += 1
                    break
                index += 1
            blocks.append(
                Block(kind="code", text="\n".join(code_lines), level=None, page=None)
            )
            continue

        if is_markdown:
            # ATX heading (# .. ######).
            heading_match = _ATX_HEADING_RE.match(line)
            if heading_match:
                level = len(heading_match.group(1))
                title = (heading_match.group(2) or "").strip()
                blocks.append(
                    Block(kind="heading", text=title, level=level, page=None)
                )
                index += 1
                continue

            # Setext heading (title followed by === or ---).
            if index + 1 < total and _SETEXT_UNDERLINE_RE.match(lines[index + 1]):
                underline = lines[index + 1].strip()
                level = 1 if underline.startswith("=") else 2
                blocks.append(
                    Block(kind="heading", text=line.strip(), level=level, page=None)
                )
                index += 2
                continue

            # GFM Markdown table.
            if _is_markdown_table_start(lines, index):
                table_lines = [lines[index], lines[index + 1]]
                index += 2
                while index < total and lines[index].strip() and "|" in lines[index]:
                    table_lines.append(lines[index])
                    index += 1
                blocks.append(
                    Block(kind="table", text="\n".join(table_lines), level=None, page=None)
                )
                continue

        # Bullet or ordered list block.
        if _LIST_ITEM_RE.match(line):
            list_lines = [line]
            index += 1
            while index < total:
                nxt = lines[index]
                if not nxt.strip():
                    break
                if _LIST_ITEM_RE.match(nxt) or nxt.startswith(("  ", "\t")):
                    list_lines.append(nxt)
                    index += 1
                    continue
                break
            blocks.append(
                Block(kind="list", text="\n".join(list_lines), level=None, page=None)
            )
            continue

        # Paragraph block: accumulate contiguous plain text lines until a structural break.
        para_lines = [line.strip()]
        index += 1
        while index < total:
            nxt = lines[index]
            if not nxt.strip():
                break
            if _FENCE_OPEN_RE.match(nxt) or _LIST_ITEM_RE.match(nxt):
                break
            if is_markdown and (
                _ATX_HEADING_RE.match(nxt) or _is_markdown_table_start(lines, index)
            ):
                break
            if (
                is_markdown
                and index + 1 < total
                and _SETEXT_UNDERLINE_RE.match(lines[index + 1])
            ):
                break
            para_lines.append(nxt.strip())
            index += 1

        blocks.append(
            Block(kind="paragraph", text=" ".join(para_lines), level=None, page=None)
        )

    metadata = {
        "char_count": len(decoded),
        "line_count": len(lines) if decoded else 0,
    }
    return ParsedDocument(
        blocks=blocks,
        metadata=metadata,
        page_count=None,
        source_format="md" if is_markdown else "txt",
    )
