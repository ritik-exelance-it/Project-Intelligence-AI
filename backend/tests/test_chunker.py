"""Unit tests for the pure-Python structure-aware document chunker."""

from __future__ import annotations

import re

import pytest

from app.ingestion.chunker import (
    DEFAULT_MAX_CHARS,
    Block,
    Chunk,
    chunk_blocks,
    default_token_counter,
    embedding_text,
)


def _word_count(text: str) -> int:
    return len(text.split())


def _assert_contiguous_indices(chunks: list[Chunk]) -> None:
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))


def _words(text: str) -> list[str]:
    return re.findall(r"\S+", text)


class TestHeadingHierarchy:
    def test_nested_and_skipped_heading_levels(self) -> None:
        blocks = [
            Block(kind="heading", text="Design", level=1, page=1),
            Block(kind="paragraph", text="System overview.", page=1),
            Block(kind="heading", text="Database", level=2, page=1),
            Block(kind="paragraph", text="Postgres schema.", page=1),
            Block(kind="heading", text="Indexes", level=3, page=2),
            Block(kind="paragraph", text="HNSW and GIN indexes.", page=2),
            # Skip level 2: H1 -> H3 -> H4 -> H2
            Block(kind="heading", text="Operations", level=1, page=3),
            Block(kind="heading", text="Alerts", level=3, page=3),
            Block(kind="paragraph", text="PagerDuty rules.", page=3),
            Block(kind="heading", text="Escalation", level=4, page=4),
            Block(kind="paragraph", text="On-call rotation.", page=4),
            Block(kind="heading", text="Backups", level=2, page=5),
            Block(kind="paragraph", text="Daily snapshots.", page=5),
        ]

        chunks = chunk_blocks(blocks)
        _assert_contiguous_indices(chunks)

        assert [c.heading_path for c in chunks] == [
            "Design",
            "Design > Database",
            "Design > Database > Indexes",
            "Operations > Alerts",
            "Operations > Alerts > Escalation",
            "Operations > Backups",
        ]
        # Never merged across headings; pages reflect each chunk's own content.
        assert [(c.page_number, c.metadata["page_end"]) for c in chunks] == [
            (1, 1),
            (1, 1),
            (2, 2),
            (3, 3),
            (4, 4),
            (5, 5),
        ]

    def test_text_before_first_heading(self) -> None:
        blocks = [
            Block(kind="paragraph", text="Executive summary before any section.", page=1),
            Block(kind="heading", text="Introduction", level=1, page=1),
            Block(kind="paragraph", text="Body of introduction.", page=1),
        ]

        chunks = chunk_blocks(blocks)
        _assert_contiguous_indices(chunks)
        assert len(chunks) == 2
        assert chunks[0].heading_path == ""
        assert chunks[0].content == "Executive summary before any section."
        assert chunks[1].heading_path == "Introduction"
        assert chunks[1].content == "Body of introduction."

    def test_never_merges_or_overlaps_across_heading(self) -> None:
        section_a = " ".join(f"alpha{i}" for i in range(120))
        section_b = " ".join(f"beta{i}" for i in range(40))
        blocks = [
            Block(kind="heading", text="Section A", level=1, page=1),
            Block(kind="paragraph", text=section_a, page=1),
            Block(kind="heading", text="Section B", level=1, page=2),
            Block(kind="paragraph", text=section_b, page=2),
        ]

        chunks = chunk_blocks(
            blocks,
            target_tokens=80,
            max_tokens=120,
            overlap_tokens=15,
            token_counter=_word_count, max_chars=None)
        _assert_contiguous_indices(chunks)
        b_chunks = [c for c in chunks if c.heading_path == "Section B"]
        assert len(b_chunks) == 1
        assert "alpha" not in b_chunks[0].content
        assert b_chunks[0].page_number == 2
        assert b_chunks[0].metadata["page_end"] == 2


class TestTables:
    def test_200_row_table_repeats_header_and_preserves_every_row(self) -> None:
        header = "| ID | Service | Status |"
        separator = "| --- | --- | --- |"
        rows = [f"| row-{i:03d} | service-{i % 7} | active |" for i in range(200)]
        table_md = "\n".join([header, separator, *rows])

        chunks = chunk_blocks(
            [
                Block(kind="heading", text="Inventory", level=1, page=1),
                Block(kind="table", text=table_md, page=1),
            ],
            target_tokens=500,
            max_tokens=800,
            overlap_tokens=60, token_counter=_word_count, max_chars=None)
        _assert_contiguous_indices(chunks)
        assert len(chunks) > 1

        seen_rows: list[str] = []
        for idx, chunk in enumerate(chunks, start=1):
            assert chunk.heading_path == "Inventory"
            assert _word_count(chunk.content) <= 800
            lines = chunk.content.splitlines()
            assert lines[0] == header
            assert lines[1] == separator
            assert chunk.metadata["table_part"] == idx
            assert chunk.metadata["table_parts"] == len(chunks)
            seen_rows.extend(lines[2:])

        assert seen_rows == rows

    def test_pipe_inside_cell_is_preserved(self) -> None:
        table_md = "\n".join(
            [
                "| Name | Expression | Notes |",
                "| --- | --- | --- |",
                r"| Alternation | a\|b | matches a or b |",
                r"| EscapedSlash | C:\\dir\|file | slash then pipe |",
                r"| Combined | x\|y\|z | three options |",
            ]
        )

        # Force splitting across chunks to verify row parsing does not break on \|.
        chunks = chunk_blocks(
            [Block(kind="table", text=table_md, page=2)],
            target_tokens=20,
            max_tokens=25,
            overlap_tokens=5, token_counter=_word_count, max_chars=None)
        _assert_contiguous_indices(chunks)
        assert len(chunks) >= 2
        combined = "\n".join(chunks_text for chunks_text in (c.content for c in chunks))
        assert r"a\|b" in combined
        assert r"C:\\dir\|file" in combined
        assert r"x\|y\|z" in combined
        for chunk in chunks:
            lines = chunk.content.splitlines()
            assert lines[0] == "| Name | Expression | Notes |"
            assert lines[1] == "| --- | --- | --- |"

    def test_table_spanning_pages_via_consecutive_blocks(self) -> None:
        header = "| Col A | Col B |"
        separator = "| --- | --- |"
        part_p2 = "\n".join([header, separator, "| p2r1 | v1 |", "| p2r2 | v2 |"])
        part_p3 = "\n".join([header, separator, "| p3r1 | v3 |", "| p3r2 | v4 |"])
        part_p4 = "\n".join([header, separator, "| p4r1 | v5 |"])

        chunks = chunk_blocks(
            [
                Block(kind="table", text=part_p2, page=2),
                Block(kind="table", text=part_p3, page=3),
                Block(kind="table", text=part_p4, page=4),
            ],
            target_tokens=500,
            max_tokens=800, token_counter=_word_count, max_chars=None)
        _assert_contiguous_indices(chunks)
        assert len(chunks) == 1
        assert chunks[0].page_number == 2
        assert chunks[0].metadata["page_end"] == 4
        assert "p2r1" in chunks[0].content
        assert "p3r2" in chunks[0].content
        assert "p4r1" in chunks[0].content

    def test_split_table_spanning_pages_tracks_exact_page_ranges(self) -> None:
        header = "| Item | Description |"
        separator = "| --- | --- |"
        blocks = [
            Block(
                kind="table",
                text="\n".join(
                    [header, separator, *(f"| p{page}r{r} | word{page}_{r} desc |" for r in range(5))]
                ),
                page=page,
            )
            for page in (1, 2, 3)
        ]

        chunks = chunk_blocks(
            blocks,
            target_tokens=35,
            max_tokens=50,
            overlap_tokens=5, token_counter=_word_count, max_chars=None)
        _assert_contiguous_indices(chunks)
        assert len(chunks) >= 2
        assert chunks[0].page_number == 1
        assert chunks[-1].metadata["page_end"] == 3
        for chunk in chunks:
            assert chunk.page_number is not None
            assert chunk.metadata["page_end"] >= chunk.page_number
            assert chunk.content.splitlines()[0] == header
            assert chunk.content.splitlines()[1] == separator

    def test_table_kept_whole_between_target_and_max(self) -> None:
        header = "| Key | Value |"
        separator = "| --- | --- |"
        # Each row is 8 tokens; 75 rows * 8 = 600 tokens (> target 500, < max 800).
        rows = [f"| key-{i:02d} | val alpha beta gamma |" for i in range(75)]
        table_md = "\n".join([header, separator, *rows])
        total = _word_count(table_md)
        assert 500 < total <= 800

        chunks = chunk_blocks([Block(kind="table", text=table_md, page=1)], token_counter=_word_count, max_chars=None)
        assert len(chunks) == 1
        assert chunks[0].content == table_md
        assert chunks[0].metadata.get("oversized") is not True

    def test_single_oversized_row_stays_whole_and_marked_oversized(self) -> None:
        header = "| Key | Payload |"
        separator = "| --- | --- |"
        huge_row = "| big | " + " ".join(f"tok{i}" for i in range(850)) + " |"
        small_row = "| small | ok |"
        table_md = "\n".join([header, separator, small_row, huge_row, small_row])

        chunks = chunk_blocks(
            [Block(kind="table", text=table_md, page=5)],
            target_tokens=500,
            max_tokens=800,
            overlap_tokens=60, token_counter=_word_count, max_chars=None)
        _assert_contiguous_indices(chunks)
        oversized = [c for c in chunks if c.metadata.get("oversized") is True]
        assert len(oversized) == 1
        assert huge_row in oversized[0].content
        assert oversized[0].content.splitlines()[0] == header
        assert oversized[0].content.splitlines()[1] == separator
        assert oversized[0].page_number == 5
        assert oversized[0].metadata["page_end"] == 5

    def test_table_caption_and_lead_in_sentence_stay_with_table(self) -> None:
        table_md = "\n".join(
            [
                "| Method | Path |",
                "| --- | --- |",
                "| GET | /api/v1/projects |",
                "| POST | /api/v1/documents/upload |",
            ]
        )
        blocks = [
            Block(
                kind="paragraph",
                text="Our backend exposes REST endpoints over HTTPS. The following table lists the endpoints:",
                page=2,
            ),
            Block(kind="table", text=table_md, page=3),
        ]

        chunks = chunk_blocks(blocks)
        _assert_contiguous_indices(chunks)
        assert len(chunks) == 2
        assert chunks[0].content == "Our backend exposes REST endpoints over HTTPS."
        assert chunks[0].page_number == 2
        assert chunks[1].content.startswith("The following table lists the endpoints:")
        assert table_md in chunks[1].content
        assert chunks[1].metadata["has_caption"] is True
        assert chunks[1].page_number == 2
        assert chunks[1].metadata["page_end"] == 3


class TestCodeBlocks:
    def test_code_fence_never_split_mid_line(self) -> None:
        code_lines = [f"value_{i} = compute_step(input_{i}, factor={i})" for i in range(60)]
        fenced = "\n".join(["```python", *code_lines, "```"])

        chunks = chunk_blocks(
            [
                Block(kind="heading", text="Implementation", level=1, page=7),
                Block(kind="code", text=fenced, page=7),
            ],
            target_tokens=40,
            max_tokens=60,
            overlap_tokens=10, token_counter=_word_count, max_chars=None)
        _assert_contiguous_indices(chunks)
        assert len(chunks) > 1

        reconstructed_lines: list[str] = []
        for chunk in chunks:
            assert _word_count(chunk.content) <= 60
            lines = chunk.content.splitlines()
            assert lines[0] == "```python"
            assert lines[-1] == "```"
            reconstructed_lines.extend(lines[1:-1])

        assert reconstructed_lines == code_lines

    def test_oversized_single_code_line_stays_whole(self) -> None:
        long_line = "x = " + " + ".join(f"var_{i}" for i in range(100))
        fenced = f"```python\n{long_line}\n```"
        chunks = chunk_blocks(
            [Block(kind="code", text=fenced, page=1)],
            target_tokens=20,
            max_tokens=30,
            overlap_tokens=5, token_counter=_word_count, max_chars=None)
        assert len(chunks) == 1
        assert chunks[0].metadata["oversized"] is True
        assert long_line in chunks[0].content


class TestEdgeCasesAndInvariants:
    def test_empty_document_and_whitespace_only(self) -> None:
        assert chunk_blocks([]) == []
        assert chunk_blocks([Block(kind="paragraph", text="   \n\t  ", page=1)]) == []
        assert chunk_blocks([Block(kind="heading", text="Empty Section", level=1, page=1)]) == []

    def test_no_page_numbers_docx(self) -> None:
        blocks = [
            Block(kind="heading", text="Architecture", level=1, page=None),
            Block(kind="paragraph", text="DOCX files have no fixed pagination.", page=None),
            Block(
                kind="table",
                text="| Layer | Tech |\n| --- | --- |\n| Backend | FastAPI |",
                page=None,
            ),
        ]

        chunks = chunk_blocks(blocks)
        _assert_contiguous_indices(chunks)
        assert len(chunks) == 2
        for chunk in chunks:
            assert chunk.page_number is None
            assert chunk.metadata["page_end"] is None

    def test_no_words_lost_and_max_size_respected_with_default_counter(self) -> None:
        para1 = " ".join(f"p1w{i}." if i % 12 == 11 else f"p1w{i}" for i in range(260))
        para2 = " ".join(f"p2w{i}" for i in range(420))  # Single long sentence -> word split.
        para3 = " ".join(f"p3w{i}" for i in range(220))
        list_block = "\n".join(f"- item_{i} detail_{i}" for i in range(40))
        blocks = [
            Block(kind="heading", text="Guide", level=1, page=1),
            Block(kind="paragraph", text=f"{para1}\n\n{para2}", page=1),
            Block(kind="list", text=list_block, page=2),
            Block(kind="paragraph", text=para3, page=3),
        ]

        chunks = chunk_blocks(
            blocks,
            target_tokens=200,
            max_tokens=300,
            overlap_tokens=30, token_counter=_word_count, max_chars=None)
        _assert_contiguous_indices(chunks)
        assert len(chunks) >= 4
        for chunk in chunks:
            assert _word_count(chunk.content) <= 300

        input_words = {
            word
            for block in blocks
            if block.kind != "heading"
            for word in _words(block.text)
        }
        output_words = {word for chunk in chunks for word in _words(chunk.content)}
        assert input_words.issubset(output_words)

    def test_prose_overlap_between_same_section_chunks(self) -> None:
        # Distinct words so overlap is directly observable.
        text = " ".join(f"word{i:03d}" for i in range(150))
        chunks = chunk_blocks(
            [
                Block(kind="heading", text="Overlap", level=1, page=1),
                Block(kind="paragraph", text=text, page=1),
            ],
            target_tokens=60,
            max_tokens=100,
            overlap_tokens=12, token_counter=_word_count, max_chars=None)
        _assert_contiguous_indices(chunks)
        assert len(chunks) >= 3
        first_words = _words(chunks[0].content)
        second_words = _words(chunks[1].content)
        overlap = set(first_words[-12:]).intersection(second_words[:12])
        assert len(overlap) == 12

    def test_injected_token_counter_respected(self) -> None:
        def char_counter(text: str) -> int:
            return len(text)

        paragraph = " ".join(f"token{i:03d}" for i in range(100))
        chunks = chunk_blocks(
            [Block(kind="paragraph", text=paragraph, page=1)],
            target_tokens=120,
            max_tokens=180,
            overlap_tokens=20,
            token_counter=char_counter, max_chars=None)
        _assert_contiguous_indices(chunks)
        assert len(chunks) > 1
        for chunk in chunks:
            assert char_counter(chunk.content) <= 180

    def test_deterministic_output(self) -> None:
        blocks = [
            Block(kind="heading", text="Alpha", level=1, page=1),
            Block(kind="paragraph", text=" ".join(f"a{i}" for i in range(300)), page=1),
            Block(kind="table", text="| K | V |\n| --- | --- |\n| x | 1 |\n| y | 2 |", page=2),
            Block(kind="code", text="```py\nprint('hi')\n```", page=2),
        ]
        first = chunk_blocks(blocks, target_tokens=100, max_tokens=150, overlap_tokens=15, token_counter=_word_count, max_chars=None)
        second = chunk_blocks(blocks, target_tokens=100, max_tokens=150, overlap_tokens=15, token_counter=_word_count, max_chars=None)
        assert first == second

    def test_invalid_arguments_raise_value_error(self) -> None:
        sample = [Block(kind="paragraph", text="hello")]
        with pytest.raises(ValueError):
            chunk_blocks(sample, target_tokens=0, token_counter=_word_count)
        with pytest.raises(ValueError):
            chunk_blocks(sample, target_tokens=500, max_tokens=400, token_counter=_word_count, max_chars=None)
        with pytest.raises(ValueError):
            chunk_blocks(sample, target_tokens=100, max_tokens=200, overlap_tokens=-1, token_counter=_word_count, max_chars=None)
        with pytest.raises(ValueError):
            chunk_blocks(sample, target_tokens=100, max_tokens=200, overlap_tokens=100, token_counter=_word_count, max_chars=None)
        with pytest.raises(ValueError):
            chunk_blocks([Block(kind="image", text="nope")])  # type: ignore[arg-type]


class TestModelInputLimit:
    def _check(self, chunks: list[Chunk]) -> None:
        _assert_contiguous_indices(chunks)
        for chunk in chunks:
            assert len(chunk.content) <= DEFAULT_MAX_CHARS
            assert len(embedding_text(chunk)) <= 2046

    def test_dense_table_repeats_header_and_keeps_every_row_whole(self) -> None:
        head = "| id | hash | url |\n| --- | --- | --- |"
        rows = [f"| {i} | {'9f86d081' * 5} | https://example.com/a/path/{i} |" for i in range(300)]
        chunks = chunk_blocks([Block(kind="table", text=head + "\n" + "\n".join(rows), page=1)])
        self._check(chunks)
        assert all(c.content.startswith(head) for c in chunks)
        assert [r for c in chunks for r in c.content.splitlines()[2:]] == rows
        assert [c.metadata["table_part"] for c in chunks] == list(range(1, len(chunks) + 1))

    def test_row_longer_than_the_model_limit_loses_no_text(self) -> None:
        payload = " ".join(f"tok{i}" for i in range(900))
        table = f"| Key | Payload |\n| --- | --- |\n| a | ok |\n| big | {payload} |\n| c | ok |"
        chunks = chunk_blocks([Block(kind="table", text=table, page=2)])
        self._check(chunks)
        joined = " ".join(c.content for c in chunks)
        assert all(f"tok{i}" in joined.split() for i in range(900))
        assert any(c.metadata.get("split_row") for c in chunks)
        assert "| c | ok |" in joined

    def test_unbroken_text_and_long_code_line(self) -> None:
        blob = "A1" * 3000
        for block in (
            Block(kind="paragraph", text=blob),
            Block(kind="code", text=f"```\n{blob}\n```"),
        ):
            chunks = chunk_blocks([block])
            self._check(chunks)
            joined = "".join(c.content.replace("```", "").replace("\n", "") for c in chunks)
            assert blob in joined or block.kind == "paragraph"
            assert joined.count("A1") >= 3000

    def test_long_heading_path_is_bounded(self) -> None:
        chunks = chunk_blocks(
            [
                Block(kind="heading", text="H" * 900, level=1),
                Block(kind="paragraph", text="word " * 2000),
            ]
        )
        self._check(chunks)

    def test_estimate_counts_dense_text_higher_than_words(self) -> None:
        assert default_token_counter("https://example.com/a1b2c3") > 10
