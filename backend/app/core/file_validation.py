"""Bounded validation for uploaded project documents."""
import codecs
import io
import re
import struct
import zipfile
import zlib
from typing import List, Optional, Set, Tuple

from fastapi import UploadFile


UPLOAD_CHUNK_SIZE = 64 * 1024
MAX_PDF_OBJECTS = 200_000
_PDF_UNSAFE_MARKER_RE = re.compile(
    rb"/(?:javascript|js|launch|embeddedfile)(?=[\s/<>\[\]()%\r\n]|$)"
)
_OOXML_MIME_TYPES = {
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
_CANONICAL_MIME_TYPES = {
    **_OOXML_MIME_TYPES,
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".xls": "application/vnd.ms-excel",
    ".csv": "text/csv",
}
_ALLOWED_MIME_TYPES = {
    ".pdf": {"application/pdf", "application/octet-stream"},
    ".docx": {_OOXML_MIME_TYPES[".docx"], "application/zip", "application/octet-stream"},
    ".txt": {"text/plain", "application/octet-stream"},
    ".md": {"text/markdown", "text/x-markdown", "text/plain", "application/octet-stream"},
    ".xlsx": {_OOXML_MIME_TYPES[".xlsx"], "application/zip", "application/octet-stream"},
    ".xls": {"application/vnd.ms-excel", "application/octet-stream"},
    ".csv": {
        "text/csv",
        "application/csv",
        "application/vnd.ms-excel",
        "text/plain",
        "application/octet-stream",
    },
}


class FileValidationError(ValueError):
    """Raised when an upload does not match an allowed file format."""


class UploadLimitExceeded(ValueError):
    """Raised when a compressed or expanded upload exceeds its configured limit."""


def validate_file_metadata(
    filename: Optional[str],
    content_type: Optional[str],
    allowed_extensions: List[str],
) -> Tuple[str, str]:
    """Validate the filename extension and declared MIME type."""
    if not filename:
        raise FileValidationError("Filename is required")

    basename = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if "." not in basename or basename.endswith("."):
        extension = ""
    else:
        extension = f".{basename.rsplit('.', 1)[-1].lower()}"

    normalized_extensions = {item.lower() for item in allowed_extensions}
    if extension not in normalized_extensions or extension not in _ALLOWED_MIME_TYPES:
        allowed = ", ".join(sorted(normalized_extensions))
        raise FileValidationError(
            f"File type '{extension}' is not supported. Allowed: {allowed}"
        )

    declared_mime = (content_type or "application/octet-stream").split(";", 1)[0].strip().lower()
    if declared_mime not in _ALLOWED_MIME_TYPES[extension]:
        raise FileValidationError(
            f"Declared MIME type '{declared_mime}' does not match '{extension}'"
        )

    return extension, _CANONICAL_MIME_TYPES[extension]


async def read_upload_limited(upload: UploadFile, max_file_size_bytes: int) -> bytes:
    """Read an upload incrementally, stopping as soon as it exceeds its byte limit."""
    content = bytearray()
    while True:
        chunk = await upload.read(UPLOAD_CHUNK_SIZE)
        if not chunk:
            break
        if len(content) + len(chunk) > max_file_size_bytes:
            raise UploadLimitExceeded("Uploaded file exceeds the configured size limit")
        content.extend(chunk)

    return bytes(content)


def validate_file_content(
    extension: str,
    file_content: bytes,
    max_archive_expanded_size_bytes: int,
    max_archive_entries: int,
) -> None:
    """Verify file signatures, text encoding, and Office archive contents."""
    if extension == ".pdf":
        if not file_content.startswith(b"%PDF-"):
            raise FileValidationError("File content is not a valid PDF")
        _validate_pdf(file_content)
        return

    if extension == ".xls":
        ole_signature = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
        if not file_content.startswith(ole_signature):
            raise FileValidationError("File content is not a valid XLS document")
        return

    if extension in {".docx", ".xlsx"}:
        required_members = (
            {"[Content_Types].xml", "word/document.xml"}
            if extension == ".docx"
            else {"[Content_Types].xml", "xl/workbook.xml"}
        )
        _validate_office_archive(
            file_content,
            required_members,
            max_archive_expanded_size_bytes,
            max_archive_entries,
        )
        return

    _validate_text_encoding(file_content)


def _validate_pdf(file_content: bytes) -> None:
    try:
        import fitz
    except ImportError as exc:
        raise FileValidationError("PDF parser is unavailable") from exc

    document = None
    try:
        document = fitz.open(stream=file_content, filetype="pdf")
        if document.is_encrypted:
            raise FileValidationError("Encrypted PDF files are not supported")
        if len(document) == 0:
            raise FileValidationError("PDF file could not be parsed")

        for page in document:
            page.get_text("text")

        lowered = file_content.lower()
        if _PDF_UNSAFE_MARKER_RE.search(lowered):
            raise FileValidationError(
                "PDF contains unsafe JavaScript, launch actions or embedded files"
            )

        # Every object must be checked: compressed object streams hide from the raw scan.
        if document.xref_length() > MAX_PDF_OBJECTS:
            raise UploadLimitExceeded("PDF contains more objects than the configured limit")
        for xref in range(1, document.xref_length()):
            obj_def = document.xref_object(xref, compressed=False)
            if obj_def and _PDF_UNSAFE_MARKER_RE.search(obj_def.encode("latin-1", "ignore").lower()):
                raise FileValidationError(
                    "PDF contains unsafe JavaScript, launch actions or embedded files"
                )
    except (FileValidationError, UploadLimitExceeded, RuntimeError, ValueError, struct.error) as exc:
        if isinstance(exc, (FileValidationError, UploadLimitExceeded)):
            raise
        raise FileValidationError("PDF file is corrupt or could not be parsed") from exc
    finally:
        if document is not None:
            document.close()


def _validate_text_encoding(file_content: bytes) -> None:
    if file_content.startswith(codecs.BOM_UTF32_LE) or file_content.startswith(codecs.BOM_UTF32_BE):
        encoding = "utf-32"
    elif file_content.startswith(codecs.BOM_UTF16_LE) or file_content.startswith(codecs.BOM_UTF16_BE):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"

    decoder = codecs.getincrementaldecoder(encoding)(errors="strict")
    try:
        for offset in range(0, len(file_content), UPLOAD_CHUNK_SIZE):
            decoded = decoder.decode(file_content[offset : offset + UPLOAD_CHUNK_SIZE])
            if "\x00" in decoded:
                raise FileValidationError("Text files must not contain binary null characters")
        decoded = decoder.decode(b"", final=True)
        if "\x00" in decoded:
            raise FileValidationError("Text files must not contain binary null characters")
    except UnicodeDecodeError as exc:
        raise FileValidationError("Text files must use UTF-8 or BOM-marked UTF-16/UTF-32") from exc


def _validate_office_archive(
    file_content: bytes,
    required_members: Set[str],
    max_expanded_size_bytes: int,
    max_entries: int,
) -> None:
    try:
        _preflight_archive_entry_count(file_content, max_entries)
        with zipfile.ZipFile(io.BytesIO(file_content)) as archive:
            entries = archive.infolist()
            if len(entries) > max_entries:
                raise UploadLimitExceeded("Office archive contains more entries than configured")

            names = set()
            for entry in entries:
                name = entry.filename
                normalized = name.replace("\\", "/")
                if name in names:
                    raise FileValidationError("Office archive contains duplicate entry names")
                names.add(name)
                if normalized.startswith("/") or ".." in normalized.split("/"):
                    raise FileValidationError("Office archive contains unsafe entry names")

            if not required_members.issubset(names):
                raise FileValidationError("Office archive is missing required document parts")

            expanded_size = 0
            for entry in entries:
                if entry.file_size > 1024 * 1024:
                    compression_ratio = entry.file_size / max(entry.compress_size, 1)
                    if compression_ratio > 100:
                        raise UploadLimitExceeded(
                            "Office archive entry exceeds the configured compression ratio"
                        )
                entry_expanded_size = _validate_zip_entry(
                    file_content,
                    entry,
                    max_expanded_size_bytes - expanded_size,
                )
                if entry_expanded_size > 1024 * 1024:
                    actual_ratio = entry_expanded_size / max(entry.compress_size, 1)
                    if actual_ratio > 100:
                        raise UploadLimitExceeded(
                            "Office archive entry exceeds the configured compression ratio"
                        )
                expanded_size += entry_expanded_size
                if expanded_size > max_expanded_size_bytes:
                    raise UploadLimitExceeded(
                        "Office archive exceeds the configured expanded-size limit"
                    )
                if entry.filename.lower().endswith("vbaproject.bin"):
                    raise FileValidationError("Office archive contains VBA macros")

                if entry.filename.lower().endswith((".xml", ".rels", ".dtd")):
                    member = archive.read(entry)
                    # Dropping NULs also exposes declarations hidden in UTF-16/32 XML.
                    upper = member.replace(b"\x00", b"").upper()
                    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
                        raise FileValidationError(
                            "Office archive XML contains a forbidden DTD or ENTITY"
                        )
    except (UploadLimitExceeded, FileValidationError):
        raise
    except (
        zipfile.BadZipFile,
        OSError,
        EOFError,
        RuntimeError,
        ValueError,
        struct.error,
        zlib.error,
    ) as exc:
        raise FileValidationError("Office archive is corrupt or uses unsupported compression") from exc


def _preflight_archive_entry_count(file_content: bytes, max_entries: int) -> None:
    search_start = max(0, len(file_content) - 22 - 65535)
    eocd_offset = file_content.rfind(b"PK\x05\x06", search_start)
    while eocd_offset >= search_start:
        if eocd_offset + 22 <= len(file_content):
            comment_length = struct.unpack_from("<H", file_content, eocd_offset + 20)[0]
            if eocd_offset + 22 + comment_length == len(file_content):
                break
        eocd_offset = file_content.rfind(b"PK\x05\x06", search_start, eocd_offset)

    if eocd_offset < search_start or eocd_offset + 22 > len(file_content):
        raise FileValidationError("Office archive is corrupt or uses unsupported compression")

    (
        _,
        disk_number,
        central_disk,
        entries_on_disk,
        declared_entries,
        central_directory_size,
        _,
        _,
    ) = struct.unpack_from("<IHHHHIIH", file_content, eocd_offset)
    if disk_number != 0 or central_disk != 0 or entries_on_disk != declared_entries:
        raise FileValidationError("Multi-disk Office archives are not supported")
    if eocd_offset >= 20 and file_content[eocd_offset - 20 : eocd_offset - 16] == b"PK\x06\x07":
        raise FileValidationError("ZIP64 Office archives are not supported")
    if declared_entries == 0xFFFF:
        raise UploadLimitExceeded("Office archive contains more entries than configured")
    has_zip64_end_record = (
        eocd_offset >= 4 and file_content[eocd_offset - 4 : eocd_offset] == b"PK\x06\x06"
    )
    if central_directory_size == 0xFFFFFFFF or has_zip64_end_record:
        raise FileValidationError("ZIP64 Office archives are not supported")

    central_start = eocd_offset - central_directory_size
    central_end = eocd_offset
    if central_start < 0:
        raise FileValidationError("Office archive is corrupt or uses unsupported compression")

    entry_count = 0
    offset = central_start
    while offset < central_end:
        if offset + 46 > central_end:
            raise FileValidationError("Office archive is corrupt or uses unsupported compression")
        if file_content[offset : offset + 4] != b"PK\x01\x02":
            raise FileValidationError("Office archive is corrupt or uses unsupported compression")
        filename_length, extra_length, comment_length = struct.unpack_from(
            "<HHH", file_content, offset + 28
        )
        record_length = 46 + filename_length + extra_length + comment_length
        if offset + record_length > central_end:
            raise FileValidationError("Office archive is corrupt or uses unsupported compression")

        entry_count += 1
        if entry_count > max_entries:
            raise UploadLimitExceeded("Office archive contains more entries than configured")
        offset += record_length

    if offset != central_end or entry_count != declared_entries:
        raise FileValidationError("Office archive is corrupt or uses unsupported compression")


def _validate_zip_entry(file_content: bytes, entry: zipfile.ZipInfo, remaining_limit: int) -> int:
    if entry.flag_bits & 0x2041:
        raise FileValidationError("Encrypted Office archives are not supported")
    if entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}:
        raise FileValidationError("Office archive uses an unsupported compression method")

    header_offset = entry.header_offset
    if header_offset < 0 or header_offset + 30 > len(file_content):
        raise FileValidationError("Office archive is corrupt or uses unsupported compression")

    (
        signature,
        _,
        local_flags,
        local_method,
        _,
        _,
        local_crc,
        local_compressed_size,
        local_file_size,
        filename_length,
        extra_length,
    ) = struct.unpack_from("<IHHHHHIIIHH", file_content, header_offset)
    if signature != 0x04034B50 or local_flags != entry.flag_bits or local_method != entry.compress_type:
        raise FileValidationError("Office archive is corrupt or uses unsupported compression")
    if not local_flags & 0x08 and (
        local_crc != entry.CRC
        or local_compressed_size != entry.compress_size
        or local_file_size != entry.file_size
    ):
        raise FileValidationError("Office archive is corrupt or uses unsupported compression")

    data_offset = header_offset + 30 + filename_length + extra_length
    data_end = data_offset + entry.compress_size
    if data_end > len(file_content):
        raise FileValidationError("Office archive is corrupt or uses unsupported compression")

    local_name = file_content[header_offset + 30 : header_offset + 30 + filename_length]
    try:
        name_encoding = "utf-8" if entry.flag_bits & 0x800 else "cp437"
        if local_name.decode(name_encoding) != entry.filename:
            raise FileValidationError("Office archive is corrupt or uses unsupported compression")
    except UnicodeDecodeError as exc:
        raise FileValidationError("Office archive is corrupt or uses unsupported compression") from exc

    checksum = 0
    expanded_size = 0

    def account_output(output: bytes) -> None:
        nonlocal checksum, expanded_size
        expanded_size += len(output)
        if expanded_size > remaining_limit:
            raise UploadLimitExceeded("Office archive exceeds the configured expanded-size limit")
        checksum = zlib.crc32(output, checksum)

    if entry.compress_type == zipfile.ZIP_STORED:
        for offset in range(data_offset, data_end, UPLOAD_CHUNK_SIZE):
            account_output(file_content[offset : min(offset + UPLOAD_CHUNK_SIZE, data_end)])
    else:
        decompressor = zlib.decompressobj(-zlib.MAX_WBITS)
        for offset in range(data_offset, data_end, UPLOAD_CHUNK_SIZE):
            compressed = file_content[offset : min(offset + UPLOAD_CHUNK_SIZE, data_end)]
            while compressed:
                output_limit = min(UPLOAD_CHUNK_SIZE, remaining_limit - expanded_size + 1)
                output = decompressor.decompress(compressed, output_limit)
                account_output(output)
                if decompressor.unused_data:
                    raise FileValidationError(
                        "Office archive is corrupt or uses unsupported compression"
                    )
                compressed = decompressor.unconsumed_tail

        if not decompressor.eof or decompressor.unused_data:
            raise FileValidationError("Office archive is corrupt or uses unsupported compression")

    if expanded_size != entry.file_size or checksum != entry.CRC:
        raise FileValidationError("Office archive is corrupt or uses unsupported compression")

    return expanded_size
