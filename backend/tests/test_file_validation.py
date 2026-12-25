"""Tests for bounded upload and Office archive validation."""
import io
import struct
import zipfile

import fitz
import pytest
from fastapi import UploadFile
from starlette.datastructures import Headers

from app.core.file_validation import (
    FileValidationError,
    UploadLimitExceeded,
    read_upload_limited,
    validate_file_content,
    validate_file_metadata,
)
from app.services.document_service import DocumentService


ALLOWED_EXTENSIONS = [".pdf", ".docx", ".txt", ".md", ".xlsx", ".xls", ".csv"]


def _office_archive(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def _minimal_pdf(text="Hello"):
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    pdf_bytes = document.tobytes()
    document.close()
    return pdf_bytes


def _validate(filename, content_type, file_content, expanded_limit=1024, entry_limit=100):
    extension, _ = validate_file_metadata(filename, content_type, ALLOWED_EXTENSIONS)
    validate_file_content(extension, file_content, expanded_limit, entry_limit)


@pytest.mark.parametrize(
    ("filename", "content_type", "content"),
    [
        ("report.pdf", "application/pdf", _minimal_pdf()),
        ("notes.txt", "text/plain", "Hello".encode("utf-8")),
        ("readme.md", "text/markdown", "# Hello".encode("utf-8")),
        ("data.csv", "text/csv", "id,name\n1,caf\u00e9\n".encode("utf-8")),
        ("sheet.xls", "application/vnd.ms-excel", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"),
        (
            "report.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            _office_archive(
                {"[Content_Types].xml": b"", "word/document.xml": b"<document/>"}
            ),
        ),
        (
            "sheet.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            _office_archive(
                {"[Content_Types].xml": b"", "xl/workbook.xml": b"<workbook/>"}
            ),
        ),
    ],
)
def test_allowed_formats_match_mime_and_content(filename, content_type, content):
    _validate(filename, content_type, content)


def test_rejects_mismatched_mime_type():
    with pytest.raises(FileValidationError, match="Declared MIME type"):
        validate_file_metadata("report.pdf", "text/plain", ALLOWED_EXTENSIONS)


def test_rejects_renamed_executable():
    with pytest.raises(FileValidationError, match="valid PDF"):
        _validate("renamed.pdf", "application/pdf", b"MZ\x90\x00not a PDF")


@pytest.mark.parametrize("content", [b"\xff", b"\x00\x01binary"])
def test_rejects_invalid_text_encoding(content):
    with pytest.raises(FileValidationError):
        _validate("notes.txt", "text/plain", content)


@pytest.mark.asyncio
async def test_bounded_reader_accepts_exact_limit_and_rejects_over_limit():
    below_limit = UploadFile(file=io.BytesIO(b"123"), headers=Headers())
    assert await read_upload_limited(below_limit, 4) == b"123"

    exact_limit = UploadFile(file=io.BytesIO(b"1234"), headers=Headers())
    assert await read_upload_limited(exact_limit, 4) == b"1234"

    too_large = UploadFile(file=io.BytesIO(b"12345"), headers=Headers())
    with pytest.raises(UploadLimitExceeded):
        await read_upload_limited(too_large, 4)


@pytest.mark.parametrize(
    ("payload_size", "should_reject"),
    [(9, False), (10, False), (11, True)],
)
def test_expanded_archive_limit_just_below_and_over(payload_size, should_reject):
    archive = _office_archive(
        {"[Content_Types].xml": b"", "word/document.xml": b"x" * payload_size}
    )
    if should_reject:
        with pytest.raises(UploadLimitExceeded, match="expanded-size"):
            _validate("report.docx", "application/zip", archive, expanded_limit=10)
    else:
        _validate("report.docx", "application/zip", archive, expanded_limit=10)


def test_expansion_limit_uses_decompressed_bytes_not_declared_size():
    content = bytearray(
        _office_archive(
            {"[Content_Types].xml": b"", "word/document.xml": b"x" * 11}
        )
    )
    member_name = b"word/document.xml"
    central_name_offset = content.find(member_name, content.find(b"PK\x01\x02"))
    central_header_offset = central_name_offset - 46
    local_header_offset = content.find(b"PK\x03\x04", 0)
    second_local_header_offset = content.find(b"PK\x03\x04", local_header_offset + 4)
    assert content[
        second_local_header_offset + 30 : second_local_header_offset + 30 + len(member_name)
    ] == member_name

    struct.pack_into("<I", content, second_local_header_offset + 22, 1)
    struct.pack_into("<I", content, central_header_offset + 24, 1)

    with pytest.raises(UploadLimitExceeded, match="expanded-size"):
        _validate("report.docx", "application/zip", bytes(content), expanded_limit=10)


@pytest.mark.parametrize(
    ("entry_count", "should_reject"),
    [(2, False), (3, False), (4, True)],
)
def test_archive_entry_limit_just_below_and_over(entry_count, should_reject):
    entries = {"[Content_Types].xml": b"", "word/document.xml": b""}
    if entry_count >= 3:
        entries["custom/extra.xml"] = b""
    if entry_count == 4:
        entries["custom/another.xml"] = b""
    archive = _office_archive(entries)

    if should_reject:
        with pytest.raises(UploadLimitExceeded, match="more entries"):
            _validate("report.docx", "application/zip", archive, entry_limit=3)
    else:
        _validate("report.docx", "application/zip", archive, entry_limit=3)


def test_nested_archives_are_counted_but_not_recursively_expanded():
    nested_archive = _office_archive({"payload.bin": b"x" * 2048})
    outer_archive = _office_archive(
        {
            "[Content_Types].xml": b"",
            "word/document.xml": b"",
            "custom/nested.zip": nested_archive,
        }
    )

    _validate(
        "report.docx",
        "application/zip",
        outer_archive,
        expanded_limit=len(nested_archive) + 1,
        entry_limit=3,
    )


def test_rejects_encrypted_archive():
    content = bytearray(
        _office_archive({"[Content_Types].xml": b"", "word/document.xml": b""})
    )
    central_offset = content.find(b"PK\x01\x02")
    local_offset = content.find(b"PK\x03\x04")
    central_flags = struct.unpack_from("<H", content, central_offset + 8)[0]
    local_flags = struct.unpack_from("<H", content, local_offset + 6)[0]
    struct.pack_into("<H", content, central_offset + 8, central_flags | 1)
    struct.pack_into("<H", content, local_offset + 6, local_flags | 1)

    with pytest.raises(FileValidationError, match="Encrypted"):
        _validate("report.docx", "application/zip", bytes(content))


def test_rejects_corrupt_office_archive():
    with pytest.raises(FileValidationError, match="corrupt"):
        _validate("report.docx", "application/zip", b"PK\x03\x04corrupt")


def test_rejects_archive_with_inconsistent_local_header():
    content = bytearray(
        _office_archive({"[Content_Types].xml": b"", "word/document.xml": b"<document/>"})
    )
    local_offset = content.find(b"PK\x03\x04")
    struct.pack_into("<I", content, local_offset + 22, 1)

    with pytest.raises(FileValidationError, match="corrupt"):
        _validate("report.docx", "application/zip", bytes(content))


@pytest.mark.asyncio
async def test_traversal_filename_does_not_control_storage_path():
    class Bucket:
        uploaded_path = None

        def upload(self, path, content, options):
            self.uploaded_path = path

    class Storage:
        def __init__(self):
            self.bucket = Bucket()

        def from_(self, name):
            assert name == "documents"
            return self.bucket

    class Database:
        def __init__(self):
            self.storage = Storage()

    database = Database()
    service = DocumentService(database)

    storage_path = await service.upload_file_to_storage(
        b"%PDF-1.7",
        r"..\..\private.pdf",
        "application/pdf",
        "document-id",
    )

    assert storage_path == database.storage.bucket.uploaded_path
    assert storage_path.startswith("document-id/")
    assert ".." not in storage_path
    assert "private" not in storage_path


def test_rejects_pdf_with_javascript_marker():
    content = _minimal_pdf()
    content = content.replace(b"%%EOF", b"/JavaScript (alert(1))\n%%EOF")
    with pytest.raises(FileValidationError, match="unsafe"):
        _validate("report.pdf", "application/pdf", content)


@pytest.mark.parametrize(
    "entry_name",
    ["../evil.xml", "evil/../../evil.xml", "/evil.xml"],
)
def test_rejects_unsafe_office_entry_names(entry_name):
    archive = _office_archive(
        {
            "[Content_Types].xml": b"",
            "word/document.xml": b"<document/>",
            entry_name: b"evil",
        }
    )
    with pytest.raises(FileValidationError, match="unsafe entry names"):
        _validate("report.docx", "application/zip", archive)


def test_rejects_duplicate_office_entry_names():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", b"")
        archive.writestr("[Content_Types].xml", b"duplicate")
        archive.writestr("word/document.xml", b"<document/>")
    with pytest.raises(FileValidationError, match="duplicate entry names"):
        _validate("report.docx", "application/zip", buffer.getvalue())


def test_rejects_vba_and_dtd_office_content():
    vba_archive = _office_archive(
        {
            "[Content_Types].xml": b"",
            "word/document.xml": b"<document/>",
            "word/vbaProject.bin": b"macro",
        }
    )
    with pytest.raises(FileValidationError, match="VBA"):
        _validate("report.docx", "application/zip", vba_archive)

    dtd_archive = _office_archive(
        {
            "[Content_Types].xml": b"<!DOCTYPE root [<!ENTITY xxe SYSTEM 'file:///etc/passwd'>]>",
            "word/document.xml": b"<document/>",
        }
    )
    with pytest.raises(FileValidationError, match="DTD or ENTITY"):
        _validate("report.docx", "application/zip", dtd_archive)


@pytest.mark.asyncio
async def test_bucket_creation_failure_does_not_reference_unset_storage_path():
    class Storage:
        def list_buckets(self):
            return []

        def create_bucket(self, *args, **kwargs):
            raise RuntimeError("bucket unavailable")

        def from_(self, name):
            raise AssertionError("upload should not be attempted")

    class Database:
        storage = Storage()

    service = DocumentService(Database())
    with pytest.raises(Exception, match="private documents Storage bucket"):
        await service.upload_file_to_storage(
            b"%PDF-1.7",
            "report.pdf",
            "application/pdf",
            "document-id",
        )


def test_rejects_uppercase_vba_project_entry():
    vba_archive = _office_archive(
        {
            "[Content_Types].xml": b"",
            "word/document.xml": b"<document/>",
            "word/VBAPROJECT.BIN": b"macro",
        }
    )
    with pytest.raises(FileValidationError, match="VBA"):
        _validate("report.docx", "application/zip", vba_archive)


def test_rejects_high_compression_ratio_office_entry():
    # ~2 MB of zeros compresses far smaller than 20 KB (> 100:1 ratio).
    archive = _office_archive(
        {
            "[Content_Types].xml": b"",
            "word/document.xml": b"0" * (2 * 1024 * 1024),
        }
    )
    with pytest.raises(UploadLimitExceeded, match="compression ratio"):
        _validate(
            "report.docx",
            "application/zip",
            archive,
            expanded_limit=10 * 1024 * 1024,
        )


def test_pdf_benign_json_path_is_not_flagged_as_javascript():
    content = _minimal_pdf("API endpoint is https://example.com/json/schema and /jsp")
    _validate("report.pdf", "application/pdf", content)


def test_pdf_js_token_is_rejected():
    content = _minimal_pdf().replace(b"%%EOF", b"/JS (alert(1))\n%%EOF")
    with pytest.raises(FileValidationError, match="unsafe"):
        _validate("report.pdf", "application/pdf", content)


def test_validator_entrypoint_returns_integrity_checks():
    from app.ingestion.validator import validate_document

    passed = validate_document(
        filename="notes.txt",
        content_type="text/plain",
        file_content=b"Hello world",
        allowed_extensions=ALLOWED_EXTENSIONS,
        max_archive_expanded_size_bytes=1024,
        max_archive_entries=100,
    )
    assert passed[0][0] == "file_integrity"
    assert passed[0][1] == "passed"

    failed = validate_document(
        filename="fake.pdf",
        content_type="application/pdf",
        file_content=b"MZnotapdf",
        allowed_extensions=ALLOWED_EXTENSIONS,
        max_archive_expanded_size_bytes=1024,
        max_archive_entries=100,
    )
    assert failed[0][0] == "file_integrity"
    assert failed[0][1] == "failed"
    assert failed[0][2] == "high"

