"""Pure-Python, structure-aware document chunker.

No network, filesystem, or database calls. Input is an ordered sequence of
``Block`` objects produced by the document parsers; output is a deterministic
list of ``Chunk`` objects ready for embedding and storage in
``document_chunks``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any, Callable, Literal, Sequence

BlockKind = Literal["heading", "paragraph", "list", "table", "code"]
VALID_BLOCK_KINDS: frozenset[str] = frozenset(
    {"heading", "paragraph", "list", "table", "code"}
)
TokenCounter = Callable[[str], int]

DEFAULT_TARGET_TOKENS = 500
DEFAULT_MAX_TOKENS = 800
DEFAULT_OVERLAP_TOKENS = 60

# A WordPiece token covers at least one character, so a character cap bounds the
# token count whatever the estimate says (nomic-embed-text, 2048-token context).
DEFAULT_MAX_CHARS = 1800
MAX_HEADING_CHARS = 200
_DOCUMENT_PREFIX = "search_document: "
_TOKEN_PIECE_RE = re.compile(r"[A-Za-z]+|\d+|\S")

_HEADING_SEPARATOR = " > "
_PARAGRAPH_SPLIT_RE = re.compile(r"\n[ \t]*\n+")
_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?])(?:[\"')\]]*)[ \t]+")
_TABLE_SEPARATOR_CELL_RE = re.compile(r"^\s*:?-{3,}:?\s*$")
_LIST_ITEM_START_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+")
_FENCE_OPEN_RE = re.compile(r"^([ \t]*)(`{3,}|~{3,})([^\n]*)$")
_EXPLICIT_CAPTION_RE = re.compile(
    r"^\s*(?:table|tbl\.?|exhibit|appendix|sheet)\b(?:\s+[\w.-]+)?\s*(?:[:.\-\u2013\u2014]|$)",
    re.IGNORECASE,
)
_TABLE_LEAD_IN_RE = re.compile(
    r"(?:\btable\b.*\bbelow\b|\bfollowing\s+table\b|\bsummarized\s+below\b|\blisted\s+below\b|\bshown\s+below\b)",
    re.IGNORECASE,
)
_ABBREVIATIONS: frozenset[str] = frozenset(
    {
        "al",
        "cf",
        "corp",
        "dr",
        "e.g",
        "eq",
        "etc",
        "fig",
        "i.e",
        "inc",
        "jr",
        "ltd",
        "mr",
        "mrs",
        "ms",
        "no",
        "pp",
        "prof",
        "sr",
        "st",
        "vol",
        "vs",
    }
)


@dataclass(frozen=True)
class Block:
    """A single structural element extracted from a document."""

    kind: BlockKind
    text: str
    level: int | None = None
    page: int | None = None


@dataclass(frozen=True)
class Chunk:
    """A retrieval-ready chunk with structural and pagination metadata."""

    chunk_index: int
    content: str
    heading_path: str
    page_number: int | None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class _DraftChunk:
    content: str
    heading_path: str
    pages: tuple[int, ...]
    metadata: dict[str, Any]


@dataclass(frozen=True)
class _ProsePiece:
    text: str
    pages: tuple[int, ...]
    kind: Literal["paragraph", "list"] = "paragraph"


@dataclass(frozen=True)
class _TableRow:
    text: str
    page: int | None


@dataclass(frozen=True)
class _ParsedTable:
    header: str | None
    separator: str | None
    rows: list[_TableRow]
    caption_pages: tuple[int, ...] = ()

    @property
    def is_markdown(self) -> bool:
        return self.header is not None and self.separator is not None


def default_token_counter(text: str) -> int:
    """Offline estimate of WordPiece tokens, used to size chunks.

    Not exact. The guarantee against overflowing the model is ``max_chars``.
    """
    total = 0
    for piece in _TOKEN_PIECE_RE.findall(text):
        if piece.isascii() and piece.isalpha():
            total += (len(piece) + 3) // 4
        elif piece.isdigit():
            total += (len(piece) + 1) // 2
        else:
            total += 1
    return total


def embedding_text(chunk: Chunk) -> str:
    """Text to send to the embedding model: prefix, section path, then content."""
    heading = chunk.heading_path[-MAX_HEADING_CHARS:]
    body = f"{heading}\n{chunk.content}" if heading else chunk.content
    return f"{_DOCUMENT_PREFIX}{body}"


def chunk_blocks(
    blocks: Sequence[Block],
    *,
    target_tokens: int = DEFAULT_TARGET_TOKENS,
    max_tokens: int = DEFAULT_MAX_TOKENS,
    overlap_tokens: int = DEFAULT_OVERLAP_TOKENS,
    token_counter: TokenCounter = default_token_counter,
    max_chars: int | None = DEFAULT_MAX_CHARS,
) -> list[Chunk]:
    """Split ordered document blocks into deterministic, structure-aware chunks.

    Parameters
    ----------
    blocks:
        Ordered structural blocks extracted from a document.
    target_tokens:
        Desired upper bound for normal prose chunks and split table parts.
    max_tokens:
        Hard upper bound for chunk size. Indivisible oversized items (such as a
        single table row, single code line, or single unbreakable token) are kept
        whole and marked with ``metadata["oversized"] = True``.
    overlap_tokens:
        Approximate token overlap carried between consecutive prose chunks
        within the same section (never across headings, tables, or code).
    token_counter:
        Pure callable returning the token count of a string.
    max_chars:
        Absolute content length limit, applied last. A table row longer than
        this is written as ``column: value`` lines and marked ``split_row``.
        ``None`` disables the limit.
    """
    if max_chars is not None and max_chars < 100:
        raise ValueError("max_chars must be at least 100")
    if target_tokens <= 0:
        raise ValueError("target_tokens must be positive")
    if max_tokens < target_tokens:
        raise ValueError("max_tokens must be greater than or equal to target_tokens")
    if overlap_tokens < 0:
        raise ValueError("overlap_tokens must be non-negative")
    if overlap_tokens >= target_tokens:
        raise ValueError("overlap_tokens must be strictly less than target_tokens")

    for block in blocks:
        if block.kind not in VALID_BLOCK_KINDS:
            raise ValueError(f"Unsupported block kind: {block.kind!r}")

    heading_stack: list[tuple[int, str]] = []
    drafts: list[_DraftChunk] = []
    prose_buffer: list[_ProsePiece] = []

    def current_heading_path() -> str:
        return _HEADING_SEPARATOR.join(title for _, title in heading_stack)

    def flush_prose() -> None:
        nonlocal prose_buffer
        if not prose_buffer:
            return
        drafts.extend(
            _pack_prose_pieces(
                prose_buffer,
                heading_path=current_heading_path(),
                target_tokens=target_tokens,
                max_tokens=max_tokens,
                overlap_tokens=overlap_tokens,
                token_counter=token_counter,
            )
        )
        prose_buffer = []

    index = 0
    total = len(blocks)
    while index < total:
        block = blocks[index]

        if block.kind == "heading":
            flush_prose()
            title = " ".join(block.text.split())
            if title:
                level = block.level if (block.level is not None and block.level >= 1) else 1
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, title))
            index += 1
            continue

        if not block.text or not block.text.strip():
            index += 1
            continue

        if block.kind == "paragraph":
            pages = (block.page,) if block.page is not None else ()
            for paragraph in _split_paragraphs(block.text):
                prose_buffer.append(_ProsePiece(text=paragraph, pages=pages, kind="paragraph"))
            index += 1
            continue

        if block.kind == "list":
            pages = (block.page,) if block.page is not None else ()
            prose_buffer.append(_ProsePiece(text=block.text.strip(), pages=pages, kind="list"))
            index += 1
            continue

        if block.kind == "code":
            flush_prose()
            drafts.extend(
                _chunk_code_block(
                    block,
                    heading_path=current_heading_path(),
                    max_tokens=max_tokens,
                    token_counter=token_counter,
                )
            )
            index += 1
            continue

        # block.kind == "table"
        table_blocks = [block]
        next_index = index + 1
        while next_index < total and blocks[next_index].kind == "table":
            candidate = blocks[next_index]
            if not candidate.text or not candidate.text.strip():
                next_index += 1
                continue
            if _can_merge_table_blocks(table_blocks[-1], candidate):
                table_blocks.append(candidate)
                next_index += 1
            else:
                break

        caption = _extract_table_caption(prose_buffer)
        flush_prose()

        parsed_table = _merge_table_blocks(table_blocks)
        drafts.extend(
            _chunk_table(
                parsed_table,
                caption=caption,
                heading_path=current_heading_path(),
                target_tokens=target_tokens,
                max_tokens=max_tokens,
                overlap_tokens=overlap_tokens,
                token_counter=token_counter,
            )
        )
        index = next_index

    flush_prose()

    if max_chars is not None:
        drafts = _enforce_char_limit(drafts, max_chars)

    chunks: list[Chunk] = []
    for chunk_index, draft in enumerate(drafts):
        page_number = min(draft.pages) if draft.pages else None
        page_end = max(draft.pages) if draft.pages else None
        metadata = dict(draft.metadata)
        metadata["page_end"] = page_end
        chunks.append(
            Chunk(
                chunk_index=chunk_index,
                content=draft.content,
                heading_path=draft.heading_path,
                page_number=page_number,
                metadata=metadata,
            )
        )
    return chunks


def _cut_text(text: str, limit: int) -> list[str]:
    """Cut at a newline or space where possible, mid-word only if unavoidable."""
    parts: list[str] = []
    while len(text) > limit:
        cut = max(text.rfind("\n", 0, limit + 1), text.rfind(" ", 0, limit + 1))
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        parts.append(text)
    return parts


def _pack_lines(lines: Sequence[str], limit: int) -> list[str]:
    """Join whole lines into parts of at most ``limit`` characters."""
    parts: list[str] = []
    current = ""
    for line in lines:
        for piece in _cut_text(line, limit) or [""]:
            candidate = f"{current}\n{piece}" if current else piece
            if len(candidate) <= limit:
                current = candidate
            else:
                parts.append(current)
                current = piece
    if current:
        parts.append(current)
    return parts


def _split_long_table(content: str, limit: int) -> list[tuple[str, bool]]:
    """Split between rows, repeating the header. Returns ``(text, split_row)``."""
    lines = content.splitlines()
    start = next(
        (
            i
            for i in range(len(lines) - 1)
            if "|" in lines[i]
            and _is_separator_row(lines[i + 1], len(_split_markdown_row(lines[i])))
        ),
        None,
    )
    if start is None:
        return [(part, False) for part in _pack_lines(lines, limit)]

    caption = "\n".join(lines[:start]).strip()
    head = f"{lines[start]}\n{lines[start + 1]}"
    if len(head) > limit // 2:  # Header too wide to repeat.
        return [(part, True) for part in _pack_lines(lines, limit)]

    names = _split_markdown_row(lines[start])
    parts: list[tuple[str, bool]] = []
    current: list[str] = []
    if caption and len(caption) + len(head) + 2 <= limit:
        prefix = f"{caption}\n\n{head}"
    else:
        parts.extend((part, False) for part in _cut_text(caption, limit))
        prefix = head

    for row in lines[start + 2 :]:
        if len("\n".join([prefix, *current, row])) <= limit:
            current.append(row)
            continue
        if current:
            parts.append(("\n".join([prefix, *current]), False))
            prefix, current = head, []
        if len(f"{prefix}\n{row}") <= limit:
            current = [row]
        else:
            fields = [f"{n}: {v}" for n, v in zip(names, _split_markdown_row(row))]
            fields.extend(_split_markdown_row(row)[len(names) :])
            parts.extend((part, True) for part in _pack_lines(fields, limit))
            prefix = head
    if current:
        parts.append(("\n".join([prefix, *current]), False))
    return parts


def _enforce_char_limit(drafts: list[_DraftChunk], limit: int) -> list[_DraftChunk]:
    result: list[_DraftChunk] = []
    tables: list[list[_DraftChunk]] = []
    for draft in drafts:
        first = len(result)
        if draft.metadata.get("chunk_type") == "table":
            if draft.metadata.get("table_part", 1) == 1 or not tables:
                tables.append([])
        if len(draft.content) <= limit:
            result.append(draft)
            if draft.metadata.get("chunk_type") == "table":
                tables[-1].append(draft)
            continue
        kind = draft.metadata.get("chunk_type")
        if kind == "table":
            pieces = _split_long_table(draft.content, limit)
        elif kind == "code":
            opening, closing, body = _extract_fence(draft.content)
            if opening is not None and closing is not None:
                room = limit - len(opening) - len(closing) - 2
                pieces = [
                    (f"{opening}\n{part}\n{closing}", False)
                    for part in _pack_lines(body, max(room, 50))
                ]
            else:
                pieces = [(part, False) for part in _pack_lines(body, limit)]
        else:
            pieces = [(part, False) for part in _cut_text(draft.content, limit)]

        for text, split_row in pieces:
            metadata = {k: v for k, v in draft.metadata.items() if k != "oversized"}
            if split_row:
                metadata["split_row"] = True
            result.append(_DraftChunk(text, draft.heading_path, draft.pages, metadata))

        if kind == "table":
            tables[-1].extend(result[first:])

    for parts in tables:
        if len(parts) > 1:
            for number, part in enumerate(parts, start=1):
                part.metadata = {**part.metadata, "table_part": number, "table_parts": len(parts)}
    return result


def _split_paragraphs(text: str) -> list[str]:
    return [part.strip() for part in _PARAGRAPH_SPLIT_RE.split(text.strip()) if part.strip()]


def _split_sentences(text: str) -> list[str]:
    """Split prose into sentences while preserving all non-whitespace tokens."""
    cleaned = text.strip()
    if not cleaned:
        return []

    raw_parts = _SENTENCE_BOUNDARY_RE.split(cleaned)
    sentences: list[str] = []
    for part in raw_parts:
        part = part.strip()
        if not part:
            continue
        if sentences and _ends_with_abbreviation(sentences[-1]):
            sentences[-1] = f"{sentences[-1]} {part}"
        else:
            sentences.append(part)
    return sentences


def _ends_with_abbreviation(segment: str) -> bool:
    stripped = segment.rstrip("\"' )]}")
    if not stripped.endswith("."):
        return False
    without_dot = stripped[:-1]
    last_token = without_dot.split()[-1] if without_dot.split() else ""
    if not last_token:
        return False
    if last_token.lower() in _ABBREVIATIONS:
        return True
    # Single uppercase initial like "J." or "A."
    if len(last_token) == 1 and last_token.isalpha() and last_token.isupper():
        return True
    return False


def _split_list_items(text: str) -> list[str]:
    """Split a list block into individual items, keeping continuation lines intact."""
    lines = text.splitlines()
    items: list[str] = []
    current: list[str] = []
    for line in lines:
        if _LIST_ITEM_START_RE.match(line) and current:
            items.append("\n".join(current).strip())
            current = [line]
        else:
            current.append(line)
    if current:
        item_text = "\n".join(current).strip()
        if item_text:
            items.append(item_text)
    return items


def _split_text_to_fit(
    text: str,
    limit: int,
    token_counter: TokenCounter,
    *,
    is_list: bool = False,
) -> list[tuple[str, bool]]:
    """Split prose recursively: paragraph -> sentence -> words.

    Returns ``(segment, is_oversized)`` pairs.
    """
    cleaned = text.strip()
    if not cleaned:
        return []
    if token_counter(cleaned) <= limit:
        return [(cleaned, False)]

    # Step 1: list items (if list block) or paragraphs.
    if is_list:
        units = _split_list_items(cleaned)
        if len(units) > 1:
            return _split_unit_list(units, limit, token_counter, is_list=False)
    else:
        paragraphs = _split_paragraphs(cleaned)
        if len(paragraphs) > 1:
            return _split_unit_list(paragraphs, limit, token_counter, is_list=False)

    # Step 2: sentences.
    sentences = _split_sentences(cleaned)
    if len(sentences) > 1:
        result: list[tuple[str, bool]] = []
        for sentence in sentences:
            if token_counter(sentence) <= limit:
                result.append((sentence, False))
            else:
                result.extend(_split_by_words(sentence, limit, token_counter))
        return result

    # Step 3: words.
    return _split_by_words(cleaned, limit, token_counter)


def _split_unit_list(
    units: Sequence[str],
    limit: int,
    token_counter: TokenCounter,
    *,
    is_list: bool,
) -> list[tuple[str, bool]]:
    result: list[tuple[str, bool]] = []
    for unit in units:
        if token_counter(unit) <= limit:
            result.append((unit, False))
        else:
            result.extend(_split_text_to_fit(unit, limit, token_counter, is_list=is_list))
    return result


def _split_by_words(
    text: str,
    limit: int,
    token_counter: TokenCounter,
) -> list[tuple[str, bool]]:
    words = text.split()
    if not words:
        return []

    segments: list[tuple[str, bool]] = []
    current_words: list[str] = []

    for word in words:
        if not current_words:
            if token_counter(word) > limit:
                segments.append((word, True))
            else:
                current_words.append(word)
            continue

        candidate = " ".join((*current_words, word))
        if token_counter(candidate) <= limit:
            current_words.append(word)
        else:
            segments.append((" ".join(current_words), False))
            if token_counter(word) > limit:
                segments.append((word, True))
                current_words = []
            else:
                current_words = [word]

    if current_words:
        segments.append((" ".join(current_words), False))
    return segments


def _extract_overlap(
    items: Sequence[_ProsePiece],
    overlap_tokens: int,
    token_counter: TokenCounter,
) -> list[_ProsePiece]:
    """Select trailing words/sentences up to ``overlap_tokens`` from a prose chunk."""
    if overlap_tokens <= 0 or not items:
        return []

    full_text = "\n\n".join(item.text for item in items)
    total_tokens = token_counter(full_text)
    if total_tokens == 0:
        return []

    # Avoid duplicating the entire previous chunk as overlap.
    cap = min(overlap_tokens, max(0, total_tokens - 1))
    if cap == 0:
        return []

    # Gather word units with their source pages from the tail.
    tail_words: list[tuple[str, tuple[int, ...]]] = []
    for item in items:
        for word in item.text.split():
            tail_words.append((word, item.pages))

    if len(tail_words) <= 1:
        return []

    chosen_words: list[str] = []
    chosen_pages: set[int] = set()
    # Leave at least the first word out so overlap is strictly a suffix.
    for word, pages in reversed(tail_words[1:]):
        candidate_words = [word, *chosen_words]
        candidate_text = " ".join(candidate_words)
        if token_counter(candidate_text) <= cap:
            chosen_words = candidate_words
            chosen_pages.update(pages)
        else:
            break

    if not chosen_words:
        return []
    return [
        _ProsePiece(
            text=" ".join(chosen_words),
            pages=tuple(sorted(chosen_pages)),
            kind="paragraph",
        )
    ]


def _join_prose(pieces: Sequence[_ProsePiece]) -> str:
    return "\n\n".join(piece.text for piece in pieces)


def _merge_pages(*page_groups: Sequence[int]) -> tuple[int, ...]:
    merged: set[int] = set()
    for group in page_groups:
        merged.update(group)
    return tuple(sorted(merged))


def _pack_prose_pieces(
    pieces: Sequence[_ProsePiece],
    *,
    heading_path: str,
    target_tokens: int,
    max_tokens: int,
    overlap_tokens: int,
    token_counter: TokenCounter,
) -> list[_DraftChunk]:
    # Expand any piece larger than target_tokens down to paragraph -> sentence -> words.
    atomic_pieces: list[tuple[_ProsePiece, bool]] = []
    for piece in pieces:
        if token_counter(piece.text) <= target_tokens:
            atomic_pieces.append((piece, False))
        else:
            for segment, oversized in _split_text_to_fit(
                piece.text,
                target_tokens,
                token_counter,
                is_list=(piece.kind == "list"),
            ):
                atomic_pieces.append(
                    (
                        _ProsePiece(text=segment, pages=piece.pages, kind=piece.kind),
                        oversized,
                    )
                )

    drafts: list[_DraftChunk] = []
    current_pieces: list[_ProsePiece] = []
    current_body_pieces: list[_ProsePiece] = []
    current_oversized = False
    previous_body_pieces: list[_ProsePiece] = []

    def emit_current() -> None:
        nonlocal current_pieces, current_body_pieces, current_oversized, previous_body_pieces
        if not current_pieces:
            return
        metadata: dict[str, Any] = {"chunk_type": "prose"}
        if current_oversized:
            metadata["oversized"] = True
        drafts.append(
            _DraftChunk(
                content=_join_prose(current_pieces),
                heading_path=heading_path,
                pages=_merge_pages(*(p.pages for p in current_pieces)),
                metadata=metadata,
            )
        )
        previous_body_pieces = current_body_pieces
        current_pieces = []
        current_body_pieces = []
        current_oversized = False

    def start_with_overlap(next_piece: _ProsePiece, next_oversized: bool) -> None:
        nonlocal current_pieces, current_body_pieces, current_oversized
        if next_oversized:
            current_pieces = [next_piece]
            current_body_pieces = [next_piece]
            current_oversized = True
            return

        overlap = _extract_overlap(previous_body_pieces, overlap_tokens, token_counter)
        if overlap:
            combined = _join_prose([*overlap, next_piece])
            if token_counter(combined) <= max_tokens:
                current_pieces = [*overlap, next_piece]
                current_body_pieces = [next_piece]
                current_oversized = False
                return

        current_pieces = [next_piece]
        current_body_pieces = [next_piece]
        current_oversized = False

    for piece, oversized in atomic_pieces:
        if oversized:
            emit_current()
            current_pieces = [piece]
            current_body_pieces = [piece]
            current_oversized = True
            emit_current()
            continue

        if not current_pieces:
            if drafts:
                start_with_overlap(piece, oversized)
            else:
                current_pieces = [piece]
                current_body_pieces = [piece]
                current_oversized = False
            continue

        candidate = _join_prose([*current_pieces, piece])
        if token_counter(candidate) <= target_tokens:
            current_pieces.append(piece)
            current_body_pieces.append(piece)
        else:
            emit_current()
            start_with_overlap(piece, oversized)

    emit_current()
    return drafts


def _split_markdown_row(line: str) -> list[str]:
    """Split a Markdown table row into cells, respecting escaped pipes (``\\|``)."""
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]

    cells: list[str] = []
    buffer: list[str] = []
    i = 0
    length = len(stripped)
    while i < length:
        ch = stripped[i]
        if ch == "\\" and i + 1 < length:
            next_ch = stripped[i + 1]
            if next_ch in {"|", "\\"}:
                buffer.append(ch)
                buffer.append(next_ch)
                i += 2
                continue
        if ch == "|":
            cells.append("".join(buffer).strip())
            buffer = []
            i += 1
            continue
        buffer.append(ch)
        i += 1

    # Ignore the empty tail created by a trailing unescaped '|'.
    tail = "".join(buffer).strip()
    if tail or not stripped.endswith("|") or stripped.endswith("\\|"):
        cells.append(tail)

    return cells


def _is_separator_row(line: str, expected_columns: int) -> bool:
    stripped = line.strip()
    if "|" not in stripped and "-" not in stripped:
        return False
    cells = _split_markdown_row(stripped)
    if not cells:
        return False
    if expected_columns and len(cells) != expected_columns:
        return False
    return all(_TABLE_SEPARATOR_CELL_RE.match(cell) for cell in cells)


def _parse_single_table(text: str, page: int | None) -> _ParsedTable:
    lines = [line.rstrip() for line in text.strip().splitlines() if line.strip()]
    if len(lines) >= 2:
        header_cells = _split_markdown_row(lines[0])
        if len(header_cells) >= 1 and ("|" in lines[0] or "|" in lines[1]):
            if _is_separator_row(lines[1], len(header_cells)):
                return _ParsedTable(
                    header=lines[0],
                    separator=lines[1],
                    rows=[_TableRow(text=row, page=page) for row in lines[2:]],
                )
    return _ParsedTable(
        header=None,
        separator=None,
        rows=[_TableRow(text=line, page=page) for line in lines],
    )


def _can_merge_table_blocks(first: Block, second: Block) -> bool:
    t1 = _parse_single_table(first.text, first.page)
    t2 = _parse_single_table(second.text, second.page)
    if not (t1.is_markdown and t2.is_markdown):
        return False
    return (
        _split_markdown_row(t1.header or "") == _split_markdown_row(t2.header or "")
        and _split_markdown_row(t1.separator or "") == _split_markdown_row(t2.separator or "")
    )


def _merge_table_blocks(blocks: Sequence[Block]) -> _ParsedTable:
    parsed = [_parse_single_table(block.text, block.page) for block in blocks]
    first = parsed[0]
    if not first.is_markdown:
        all_rows = [row for table in parsed for row in table.rows]
        return _ParsedTable(header=None, separator=None, rows=all_rows)
    all_rows = [row for table in parsed for row in table.rows]
    return _ParsedTable(header=first.header, separator=first.separator, rows=all_rows)


def _is_table_caption_or_lead_in(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return False
    if _EXPLICIT_CAPTION_RE.match(stripped):
        return True
    if stripped.endswith(":") and len(stripped.split()) <= 40:
        return True
    if _TABLE_LEAD_IN_RE.search(stripped) and len(stripped.split()) <= 40:
        return True
    return False


def _extract_table_caption(prose_buffer: list[_ProsePiece]) -> _ProsePiece | None:
    """Detach a trailing caption or lead-in sentence from ``prose_buffer`` if present."""
    if not prose_buffer:
        return None
    last = prose_buffer[-1]
    if last.kind != "paragraph":
        return None

    text = last.text.strip()
    if not text:
        return None

    # Keep short explicit caption paragraphs intact (e.g. "Table 1: Roles. UTC times.").
    if _EXPLICIT_CAPTION_RE.match(text) and len(text.split()) <= 40:
        prose_buffer.pop()
        return last

    # For multi-sentence paragraphs, detach only the final sentence if it is a lead-in.
    sentences = _split_sentences(text)
    if len(sentences) > 1:
        if _is_table_caption_or_lead_in(sentences[-1]):
            caption_text = sentences[-1]
            remaining = " ".join(sentences[:-1]).strip()
            prose_buffer[-1] = _ProsePiece(text=remaining, pages=last.pages, kind="paragraph")
            return _ProsePiece(text=caption_text, pages=last.pages, kind="paragraph")
        return None

    if _is_table_caption_or_lead_in(text):
        prose_buffer.pop()
        return last

    return None


def _render_table(
    header: str | None,
    separator: str | None,
    rows: Sequence[_TableRow],
    caption: str | None = None,
) -> str:
    lines: list[str] = []
    if header is not None and separator is not None:
        lines.append(header)
        lines.append(separator)
    lines.extend(row.text for row in rows)
    table_text = "\n".join(lines)
    if caption:
        return f"{caption}\n\n{table_text}" if table_text else caption
    return table_text


def _chunk_table(
    table: _ParsedTable,
    *,
    caption: _ProsePiece | None,
    heading_path: str,
    target_tokens: int,
    max_tokens: int,
    overlap_tokens: int,
    token_counter: TokenCounter,
) -> list[_DraftChunk]:
    caption_text = caption.text if caption is not None else None
    caption_pages = caption.pages if caption is not None else ()
    table_pages = tuple(sorted({row.page for row in table.rows if row.page is not None}))

    # Whole table (+ caption) fits within hard maximum.
    whole_with_caption = _render_table(table.header, table.separator, table.rows, caption_text)
    if token_counter(whole_with_caption) <= max_tokens:
        metadata: dict[str, Any] = {"chunk_type": "table"}
        if caption is not None:
            metadata["has_caption"] = True
        return [
            _DraftChunk(
                content=whole_with_caption,
                heading_path=heading_path,
                pages=_merge_pages(caption_pages, table_pages),
                metadata=metadata,
            )
        ]

    # Empty data rows (header + separator only) still exceeding max_tokens.
    if not table.rows:
        drafts: list[_DraftChunk] = []
        if caption is not None:
            drafts.extend(
                _pack_prose_pieces(
                    [caption],
                    heading_path=heading_path,
                    target_tokens=target_tokens,
                    max_tokens=max_tokens,
                    overlap_tokens=overlap_tokens,
                    token_counter=token_counter,
                )
            )
        table_only = _render_table(table.header, table.separator, ())
        drafts.append(
            _DraftChunk(
                content=table_only,
                heading_path=heading_path,
                pages=(),
                metadata={
                    "chunk_type": "table",
                    "oversized": token_counter(table_only) > max_tokens,
                },
            )
        )
        return drafts

    # Decide whether caption can attach to the first part without forcing an oversized row.
    prefix_caption: str | None = caption_text
    prefix_caption_pages: tuple[int, ...] = caption_pages
    leading_drafts: list[_DraftChunk] = []
    if caption is not None:
        first_row_with_caption = _render_table(
            table.header, table.separator, [table.rows[0]], caption_text
        )
        first_row_only = _render_table(table.header, table.separator, [table.rows[0]])
        if token_counter(first_row_with_caption) > max_tokens and token_counter(first_row_only) <= max_tokens:
            # Keep row 1 valid by emitting an oversized caption separately.
            leading_drafts.extend(
                _pack_prose_pieces(
                    [caption],
                    heading_path=heading_path,
                    target_tokens=target_tokens,
                    max_tokens=max_tokens,
                    overlap_tokens=overlap_tokens,
                    token_counter=token_counter,
                )
            )
            prefix_caption = None
            prefix_caption_pages = ()

    parts: list[tuple[list[_TableRow], str | None, tuple[int, ...], bool]] = []
    current_rows: list[_TableRow] = []
    active_caption = prefix_caption
    active_caption_pages = prefix_caption_pages

    for row in table.rows:
        if not current_rows:
            single_text = _render_table(table.header, table.separator, [row], active_caption)
            if token_counter(single_text) > max_tokens:
                parts.append(([row], active_caption, active_caption_pages, True))
                active_caption = None
                active_caption_pages = ()
            else:
                current_rows = [row]
            continue

        candidate = _render_table(
            table.header, table.separator, [*current_rows, row], active_caption
        )
        if token_counter(candidate) <= target_tokens:
            current_rows.append(row)
        else:
            parts.append((current_rows, active_caption, active_caption_pages, False))
            active_caption = None
            active_caption_pages = ()

            single_text = _render_table(table.header, table.separator, [row])
            if token_counter(single_text) > max_tokens:
                parts.append(([row], None, (), True))
                current_rows = []
            else:
                current_rows = [row]

    if current_rows:
        parts.append((current_rows, active_caption, active_caption_pages, False))

    total_parts = len(parts)
    drafts = list(leading_drafts)
    for part_index, (rows, part_caption, part_caption_pages, oversized) in enumerate(parts, start=1):
        content = _render_table(table.header, table.separator, rows, part_caption)
        row_pages = tuple(sorted({row.page for row in rows if row.page is not None}))
        metadata = {
            "chunk_type": "table",
            "table_part": part_index,
            "table_parts": total_parts,
        }
        if part_caption is not None:
            metadata["has_caption"] = True
        if oversized:
            metadata["oversized"] = True
        drafts.append(
            _DraftChunk(
                content=content,
                heading_path=heading_path,
                pages=_merge_pages(part_caption_pages, row_pages),
                metadata=metadata,
            )
        )
    return drafts


def _extract_fence(text: str) -> tuple[str | None, str | None, list[str]]:
    """If ``text`` is a fenced code block, return ``(open_line, close_line, body_lines)``."""
    lines = text.splitlines()
    if len(lines) >= 2:
        match = _FENCE_OPEN_RE.match(lines[0])
        if match:
            indent, marker, _ = match.groups()
            char = marker[0]
            min_len = len(marker)
            closing_re = re.compile(rf"^[ \t]*{re.escape(char)}{{{min_len},}}[ \t]*$")
            if closing_re.match(lines[-1]):
                body = lines[1:-1]
                # Ensure the fence marker is still valid for the body.
                return lines[0], f"{indent}{marker}", body
    return None, None, lines


def _chunk_code_block(
    block: Block,
    *,
    heading_path: str,
    max_tokens: int,
    token_counter: TokenCounter,
) -> list[_DraftChunk]:
    text = block.text.strip("\n")
    pages = (block.page,) if block.page is not None else ()

    if token_counter(text) <= max_tokens:
        return [
            _DraftChunk(
                content=text,
                heading_path=heading_path,
                pages=pages,
                metadata={"chunk_type": "code"},
            )
        ]

    open_fence, close_fence, body_lines = _extract_fence(text)

    def render_lines(lines: Sequence[str]) -> str:
        if open_fence is not None and close_fence is not None:
            return "\n".join([open_fence, *lines, close_fence])
        return "\n".join(lines)

    if not body_lines:
        return [
            _DraftChunk(
                content=text,
                heading_path=heading_path,
                pages=pages,
                metadata={"chunk_type": "code", "oversized": True},
            )
        ]

    drafts: list[_DraftChunk] = []
    current_lines: list[str] = []

    for line in body_lines:
        if not current_lines:
            single = render_lines([line])
            if token_counter(single) > max_tokens:
                drafts.append(
                    _DraftChunk(
                        content=single,
                        heading_path=heading_path,
                        pages=pages,
                        metadata={"chunk_type": "code", "oversized": True},
                    )
                )
            else:
                current_lines = [line]
            continue

        candidate = render_lines([*current_lines, line])
        if token_counter(candidate) <= max_tokens:
            current_lines.append(line)
        else:
            drafts.append(
                _DraftChunk(
                    content=render_lines(current_lines),
                    heading_path=heading_path,
                    pages=pages,
                    metadata={"chunk_type": "code"},
                )
            )
            single = render_lines([line])
            if token_counter(single) > max_tokens:
                drafts.append(
                    _DraftChunk(
                        content=single,
                        heading_path=heading_path,
                        pages=pages,
                        metadata={"chunk_type": "code", "oversized": True},
                    )
                )
                current_lines = []
            else:
                current_lines = [line]

    if current_lines:
        drafts.append(
            _DraftChunk(
                content=render_lines(current_lines),
                heading_path=heading_path,
                pages=pages,
                metadata={"chunk_type": "code"},
            )
        )
    return drafts
