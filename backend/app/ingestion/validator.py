"""Format and integrity validation for uploaded documents."""

import io
import re
import unicodedata
import zipfile
from typing import Iterable

from app.core.file_validation import (
    FileValidationError,
    UploadLimitExceeded,
    validate_file_content,
    validate_file_metadata,
)


def validate_document(
    filename: str,
    content_type: str,
    file_content: bytes,
    allowed_extensions: Iterable[str],
    max_archive_expanded_size_bytes: int,
    max_archive_entries: int,
) -> list[tuple[str, str, str, str]]:
    """Run format validation and return validation-check records."""
    try:
        extension, _ = validate_file_metadata(
            filename,
            content_type,
            list(allowed_extensions),
        )
        validate_file_content(
            extension,
            file_content,
            max_archive_expanded_size_bytes,
            max_archive_entries,
        )
    except (FileValidationError, UploadLimitExceeded) as exc:
        return [
            (
                "file_integrity",
                "failed",
                "high",
                str(exc),
            )
        ]

    office_warnings = _office_archive_warnings(file_content, extension)
    if office_warnings:
        return [
            (
                "file_integrity",
                "review_required",
                "high",
                warning,
            )
            for warning in office_warnings
        ]

    return [
        (
            "file_integrity",
            "passed",
            "info",
            "File format and archive integrity checks passed",
        )
    ]


def _office_archive_warnings(file_content: bytes, extension: str) -> list[str]:
    if extension not in {".docx", ".xlsx"}:
        return []

    warnings: list[str] = []
    with zipfile.ZipFile(io.BytesIO(file_content)) as archive:
        for entry in archive.infolist():
            upper_name = entry.filename.upper()
            if upper_name.endswith("VBAPROJECT.BIN"):
                warnings.append("Office archive contains VBA macros")
            if entry.filename.lower().endswith((".xml", ".rels", ".dtd")):
                member = archive.read(entry).upper()
                if b"<!DOCTYPE" in member or b"<!ENTITY" in member:
                    warnings.append("Office archive XML contains a DTD or ENTITY")
    return warnings
