"""Unit tests for multi-format document extractors and the unified parser."""

from __future__ import annotations

import io

import fitz
import openpyxl
import pytest
from docx import Document
from docx.shared import Pt

from app.ingestion.chunker import chunk_blocks
from app.ingestion.extractors import (
    DocumentParseError,
    ParsedDocument,
    escape_markdown_cell,
    format_markdown_table,
)
from app.ingestion.parser import parse_document


class TestFormattingHelpers:
    def test_escape_markdown_cell(self) -> None:
        assert escape_markdown_cell(None) == ""
        assert escape_markdown_cell("  a\nb  ") == "a b"
        assert escape_markdown_cell("a | b") == r"a \| b"
        assert escape_markdown_cell(r"C:\dir|file") == r"C:\\dir\|file"

    def test_format_markdown_table(self) -> None:
        table = format_markdown_table([["Col A", "Col | B"], ["1", "2"], ["", ""]])
        assert table == "\n".join(
            [
                r"| Col A | Col \| B |",
                "| --- | --- |",
                "| 1 | 2 |",
            ]
        )
        assert format_markdown_table([]) == ""
        assert format_markdown_table([["", None]]) == ""


class TestPdfExtractor:
    def test_extracts_pages_headings_paragraphs_and_tables(self) -> None:
        doc = fitz.open()
        doc.set_metadata({"title": "Architecture Spec", "author": "Platform Team"})

        # Page 1: Heading + body paragraph.
        page1 = doc.new_page()
        page1.insert_text((72, 72), "System Architecture", fontsize=20, fontname="helv")
        page1.insert_text(
            (72, 120),
            "This document describes the FastAPI backend and Supabase storage.",
            fontsize=11,
            fontname="helv",
        )
        page1.insert_text(
            (72, 145),
            "Additional context about the ingestion worker and validation pipeline.",
            fontsize=11,
            fontname="helv",
        )

        # Page 2: Subheading + bordered table.
        page2 = doc.new_page()
        page2.insert_text((72, 72), "Service Matrix", fontsize=16, fontname="helv")
        x_cols = [72, 220, 380]
        y_rows = [110, 140, 170]
        for y in y_rows:
            page2.draw_line((x_cols[0], y), (x_cols[-1], y))
        for x in x_cols:
            page2.draw_line((x, y_rows[0]), (x, y_rows[-1]))
        page2.insert_text((80, 130), "Layer", fontsize=11)
        page2.insert_text((228, 130), "Technology", fontsize=11)
        page2.insert_text((80, 160), "Backend", fontsize=11)
        page2.insert_text((228, 160), "FastAPI", fontsize=11)

        pdf_bytes = doc.tobytes()
        doc.close()

        parsed = parse_document("spec.pdf", pdf_bytes)
        assert isinstance(parsed, ParsedDocument)
        assert parsed.source_format == "pdf"
        assert parsed.page_count == 2
        assert parsed.metadata["title"] == "Architecture Spec"
        assert parsed.metadata["author"] == "Platform Team"

        headings = [b for b in parsed.blocks if b.kind == "heading"]
        assert len(headings) >= 2
        assert headings[0].text == "System Architecture"
        assert headings[0].level == 1
        assert headings[0].page == 1
        assert headings[1].text == "Service Matrix"
        assert headings[1].level == 2
        assert headings[1].page == 2

        tables = [b for b in parsed.blocks if b.kind == "table"]
        assert len(tables) == 1
        assert tables[0].page == 2
        assert "Layer" in tables[0].text
        assert "FastAPI" in tables[0].text

        chunks = chunk_blocks(parsed.blocks)
        assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
        assert any(c.heading_path == "System Architecture > Service Matrix" for c in chunks)

    def test_corrupt_pdf_raises_parse_error(self) -> None:
        with pytest.raises(DocumentParseError):
            parse_document(".pdf", b"not a valid pdf")


class TestDocxExtractor:
    def test_extracts_headings_lists_code_and_tables_in_order(self) -> None:
        document = Document()
        document.core_properties.title = "Design Doc"
        document.core_properties.author = "Engineering"

        document.add_heading("Design", level=1)
        document.add_paragraph("Overview paragraph before the database section.")
        document.add_heading("Database", level=2)
        document.add_paragraph("First bullet", style="List Bullet")
        document.add_paragraph("Second bullet", style="List Bullet")

        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "Field"
        table.cell(0, 1).text = "Type | Constraint"
        table.cell(1, 0).text = "id"
        table.cell(1, 1).text = "UUID PRIMARY KEY"

        code_para = document.add_paragraph()
        run = code_para.add_run("SELECT * FROM document_chunks;")
        run.font.name = "Consolas"
        run.font.size = Pt(10)

        document.add_paragraph("Closing note after code.")

        buffer = io.BytesIO()
        document.save(buffer)

        parsed = parse_document("design.docx", buffer.getvalue())
        assert parsed.source_format == "docx"
        assert parsed.page_count is None
        assert parsed.metadata["title"] == "Design Doc"
        assert all(b.page is None for b in parsed.blocks)

        kinds = [b.kind for b in parsed.blocks]
        assert kinds == ["heading", "paragraph", "heading", "list", "table", "code", "paragraph"]
        assert parsed.blocks[0].level == 1
        assert parsed.blocks[2].level == 2
        assert r"Type \| Constraint" in parsed.blocks[4].text

        chunks = chunk_blocks(parsed.blocks)
        assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
        assert all(c.page_number is None and c.metadata["page_end"] is None for c in chunks)
        assert any(c.heading_path == "Design > Database" for c in chunks)

    def test_corrupt_docx_raises_parse_error(self) -> None:
        with pytest.raises(DocumentParseError):
            parse_document("broken.docx", b"not a docx zip")


class TestTextAndMarkdownExtractor:
    def test_markdown_preserves_headings_lists_tables_and_code_fences(self) -> None:
        md = "\n".join(
            [
                "# Project Overview",
                "",
                "Intro line one",
                "continued on line two.",
                "",
                "Subheading",
                "----------",
                "",
                "- alpha",
                "- beta",
                "",
                "```python",
                "def greet():",
                "    return 'hello'",
                "```",
                "",
                "| Key | Pattern |",
                "| --- | --- |",
                r"| Or | a\|b |",
            ]
        )

        parsed = parse_document("README.md", md.encode("utf-8"))
        assert parsed.source_format == "md"
        assert parsed.page_count is None
        kinds = [b.kind for b in parsed.blocks]
        assert kinds == ["heading", "paragraph", "heading", "list", "code", "table"]
        assert parsed.blocks[0].level == 1
        assert parsed.blocks[0].text == "Project Overview"
        assert parsed.blocks[2].level == 2
        assert parsed.blocks[2].text == "Subheading"
        assert "def greet():" in parsed.blocks[4].text
        assert r"a\|b" in parsed.blocks[5].text

    def test_plain_text_handles_utf16_bom_and_keeps_hash_comments_as_paragraphs(self) -> None:
        content = "# Not a heading in txt\n\nSecond paragraph.\n\n- item 1\n- item 2"
        parsed = parse_document("notes.txt", content.encode("utf-16"))
        assert parsed.source_format == "txt"
        assert [b.kind for b in parsed.blocks] == ["paragraph", "paragraph", "list"]

    def test_rejects_null_bytes_and_invalid_utf8(self) -> None:
        with pytest.raises(DocumentParseError):
            parse_document("bad.txt", b"hello\x00world")
        with pytest.raises(DocumentParseError):
            parse_document("bad.txt", b"\xff\xfe\x00")


class TestSpreadsheetExtractor:
    def test_xlsx_preserves_sheet_headings_and_escapes_pipes(self) -> None:
        wb = openpyxl.Workbook()
        wb.properties.title = "Metrics Workbook"

        ws1 = wb.active
        ws1.title = "Endpoints"
        ws1.append(["Method", "Path", "Notes"])
        ws1.append(["GET", "/projects", "List | Filter"])
        ws1.append(["POST", "/documents/upload", "Upload file"])
        ws1.append([None, None, None])

        ws2 = wb.create_sheet("EmptySheet")
        ws2.append([None, None])

        ws3 = wb.create_sheet("Config")
        ws3.append(["Key", "Value"])
        ws3.append(["MAX_MB", 50])

        buffer = io.BytesIO()
        wb.save(buffer)
        wb.close()

        parsed = parse_document("metrics.xlsx", buffer.getvalue())
        assert parsed.source_format == "xlsx"
        assert parsed.page_count is None
        assert parsed.metadata["title"] == "Metrics Workbook"
        assert parsed.metadata["sheet_count"] == 3
        assert [b.kind for b in parsed.blocks] == ["heading", "table", "heading", "table"]
        assert parsed.blocks[0].text == "Endpoints"
        assert r"List \| Filter" in parsed.blocks[1].text
        assert parsed.blocks[2].text == "Config"
        assert "MAX_MB" in parsed.blocks[3].text

        chunks = chunk_blocks(parsed.blocks)
        assert [c.heading_path for c in chunks] == ["Endpoints", "Config"]

    def test_csv_extraction_and_empty_csv(self) -> None:
        csv_bytes = 'Name,Expression\nOr,"a | b"\nLine,"hello\nworld"\n'.encode("utf-8")
        parsed = parse_document("data.csv", csv_bytes)
        assert parsed.source_format == "csv"
        assert parsed.metadata == {"row_count": 3, "column_count": 2}
        assert len(parsed.blocks) == 1
        assert parsed.blocks[0].kind == "table"
        assert r"a \| b" in parsed.blocks[0].text
        assert "hello world" in parsed.blocks[0].text

        empty = parse_document(".csv", b"   \n  ")
        assert empty.blocks == []
        assert empty.metadata["row_count"] == 0

    def test_unsupported_extension_raises_parse_error(self) -> None:
        with pytest.raises(DocumentParseError):
            parse_document("archive.zip", b"PK\x03\x04")
