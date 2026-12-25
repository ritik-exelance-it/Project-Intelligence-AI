"""Tests for document storage cleanup and duplicate-error handling."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from postgrest.exceptions import APIError

from app.services.document_service import (
    DocumentService,
    DuplicateDocumentError,
    StorageCleanupError,
)


def _service_with_document_paths(storage_paths, storage_remove=None):
    database = Mock()
    versions_query = Mock()
    versions_query.select.return_value = versions_query
    versions_query.eq.return_value = versions_query
    versions_query.execute.return_value = SimpleNamespace(
        data=[{"storage_path": path} for path in storage_paths]
    )

    documents_query = Mock()
    documents_query.delete.return_value = documents_query
    documents_query.eq.return_value = documents_query
    documents_query.execute.return_value = SimpleNamespace(data=[{"id": "document-id"}])

    database.table.side_effect = lambda name: (
        versions_query if name == "document_versions" else documents_query
    )
    storage_api = Mock()
    if storage_remove is not None:
        storage_api.remove.side_effect = storage_remove
    database.storage.from_.return_value = storage_api

    return DocumentService(database), documents_query, storage_api


@pytest.mark.asyncio
async def test_document_delete_removes_storage_before_database_row():
    operations = []

    def remove(paths):
        operations.append(("storage", paths))
        return []

    service, documents_query, _ = _service_with_document_paths(
        ["document-id/version-1.pdf"],
        storage_remove=remove,
    )
    documents_query.execute.side_effect = lambda: (
        operations.append(("database", None)) or SimpleNamespace(data=[{"id": "document-id"}])
    )

    assert await service.delete_document(
        "document-id",
        extra_storage_paths=["document-id/rollback.pdf"],
    )
    assert operations == [
        ("storage", ["document-id/version-1.pdf", "document-id/rollback.pdf"]),
        ("database", None),
    ]


@pytest.mark.asyncio
async def test_failed_storage_cleanup_keeps_document_row():
    service, documents_query, storage_api = _service_with_document_paths(
        ["document-id/version-1.pdf"],
        storage_remove=RuntimeError("storage unavailable"),
    )

    with pytest.raises(StorageCleanupError):
        await service.delete_document("document-id")

    storage_api.remove.assert_called_once_with(["document-id/version-1.pdf"])
    documents_query.delete.assert_not_called()


@pytest.mark.asyncio
async def test_failed_upload_attempts_to_remove_partial_storage_object():
    service, _, storage_api = _service_with_document_paths(
        [],
        storage_remove=RuntimeError("storage cleanup unavailable"),
    )
    storage_api.upload.side_effect = RuntimeError("upload response failed")

    with pytest.raises(StorageCleanupError) as error:
        await service.upload_file_to_storage(
            b"%PDF-1.7",
            "report.pdf",
            "application/pdf",
            "document-id",
        )

    storage_api.remove.assert_called_once()
    assert isinstance(error.value.storage_path, str)
    assert error.value.storage_path.startswith("document-id/")


@pytest.mark.asyncio
async def test_unique_hash_violation_becomes_duplicate_document_error():
    database = Mock()
    insert_query = Mock()
    insert_query.execute.side_effect = APIError(
        {
            "code": "23505",
            "message": (
                'duplicate key value violates unique constraint '
                '"uq_document_versions_project_sha256_hash"'
            ),
        }
    )
    database.table.return_value.insert.return_value = insert_query
    service = DocumentService(database)

    with pytest.raises(DuplicateDocumentError, match="identical content"):
        await service.create_document_version(
            document_id="document-id",
            filename="report.pdf",
            storage_path="document-id/report.pdf",
            mime_type="application/pdf",
            file_size=8,
            sha256_hash="a" * 64,
        )


@pytest.mark.asyncio
async def test_unique_hash_violation_in_details_becomes_duplicate_document_error():
    database = Mock()
    insert_query = Mock()
    insert_query.execute.side_effect = APIError(
        {
            "code": "23505",
            "message": "duplicate key value violates unique constraint",
            "details": 'Constraint "uq_document_versions_project_sha256_hash"',
        }
    )
    database.table.return_value.insert.return_value = insert_query
    service = DocumentService(database)

    with pytest.raises(DuplicateDocumentError, match="identical content"):
        await service.create_document_version(
            document_id="document-id",
            filename="report.pdf",
            storage_path="document-id/report.pdf",
            mime_type="application/pdf",
            file_size=8,
            sha256_hash="a" * 64,
        )


@pytest.mark.asyncio
async def test_upload_storage_path_normalizes_extension_without_trailing_dot():
    service, _, storage_api = _service_with_document_paths([])

    path_upper = await service.upload_file_to_storage(
        b"%PDF-1.7",
        "Report.PDF",
        "application/pdf",
        "document-id",
    )
    path_no_ext = await service.upload_file_to_storage(
        b"plain text",
        "README",
        "text/plain",
        "document-id",
    )

    assert path_upper.endswith(".pdf")
    assert not path_no_ext.endswith(".")
    assert storage_api.upload.call_count == 2


@pytest.mark.asyncio
async def test_successful_version_creation_uses_database_allocated_number():
    database = Mock()
    version_query = Mock()
    version_query.insert.return_value = version_query
    version_query.execute.return_value = SimpleNamespace(
        data=[
            {
                "id": "version-id",
                "document_id": "document-id",
                "version_number": 3,
                "original_filename": "report.pdf",
                "storage_path": "document-id/report.pdf",
                "mime_type": "application/pdf",
                "file_size": 8,
                "sha256_hash": "a" * 64,
                "status": "uploaded",
                "created_at": "2026-12-22T00:00:00Z",
            }
        ]
    )

    document_query = Mock()
    document_query.update.return_value = document_query
    document_query.eq.return_value = document_query
    document_query.execute.return_value = SimpleNamespace(data=[])
    database.table.side_effect = lambda name: (
        version_query if name == "document_versions" else document_query
    )
    service = DocumentService(database)

    version = await service.create_document_version(
        document_id="document-id",
        filename="report.pdf",
        storage_path="document-id/report.pdf",
        mime_type="application/pdf",
        file_size=8,
        sha256_hash="a" * 64,
    )

    assert version.version_number == 3
    document_query.update.assert_called_once_with(
        {"current_version_id": "version-id", "status": "uploaded"}
    )


@pytest.mark.asyncio
async def test_duplicate_hash_check_falls_back_for_unmigrated_schema():
    database = Mock()
    project_versions_query = Mock()
    project_versions_query.select.return_value = project_versions_query
    project_versions_query.eq.return_value = project_versions_query
    project_versions_query.limit.return_value = project_versions_query
    project_versions_query.execute.side_effect = APIError(
        {
            "code": "42703",
            "message": "column document_versions.project_id does not exist",
        }
    )

    all_versions_query = Mock()
    all_versions_query.select.return_value = all_versions_query
    all_versions_query.eq.return_value = all_versions_query
    all_versions_query.execute.return_value = SimpleNamespace(
        data=[{"document_id": "document-id"}]
    )

    documents_query = Mock()
    documents_query.select.return_value = documents_query
    documents_query.in_.return_value = documents_query
    documents_query.execute.return_value = SimpleNamespace(
        data=[{"id": "document-id", "project_id": "project-id"}]
    )

    document_versions_calls = iter([project_versions_query, all_versions_query])

    def table(name):
        if name == "document_versions":
            return next(document_versions_calls)
        return documents_query

    database.table.side_effect = table
    service = DocumentService(database)

    with pytest.raises(DuplicateDocumentError, match="identical content"):
        await service.ensure_unique_file_hash("project-id", "a" * 64)
