"""Format and integrity validation entrypoint for uploaded documents."""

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
    """Run format and archive validation and return validation-check records.

    Reuses ``app.core.file_validation`` as the single source of truth so rules
    are neither weakened nor duplicated.
    """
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

    return [
        (
            "file_integrity",
            "passed",
            "info",
            "File format and archive integrity checks passed",
        )
    ]
