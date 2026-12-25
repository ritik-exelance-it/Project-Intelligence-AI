"""Local PostgreSQL integration tests for concurrent document version inserts."""
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import psycopg2
import pytest
from psycopg2.errors import UniqueViolation

from app.core.local_test_guard import require_local_supabase_url


pytestmark = pytest.mark.integration
_DATABASE_URL = os.getenv("LOCAL_SUPABASE_DB_URL")


def _connect():
    if not _DATABASE_URL:
        pytest.skip("Set LOCAL_SUPABASE_DB_URL to run local Supabase integration tests")
    require_local_supabase_url(_DATABASE_URL, "LOCAL_SUPABASE_DB_URL")
    return psycopg2.connect(_DATABASE_URL)


@pytest.fixture
def project_and_documents():
    project_id = uuid4()
    document_ids = [uuid4(), uuid4()]
    connection = _connect()
    try:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO public.projects (id, name, slug) VALUES (%s, %s, %s)",
                    (str(project_id), "Batch 3 integration project", f"batch3-{project_id}"),
                )
                for index, document_id in enumerate(document_ids):
                    cursor.execute(
                        "INSERT INTO public.documents (id, project_id, title) "
                        "VALUES (%s, %s, %s)",
                        (str(document_id), str(project_id), f"Batch 3 document {index}"),
                    )
        yield project_id, document_ids
    finally:
        with connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM public.document_versions WHERE project_id = %s",
                    (str(project_id),),
                )
                cursor.execute(
                    "DELETE FROM public.documents WHERE project_id = %s",
                    (str(project_id),),
                )
                cursor.execute(
                    "DELETE FROM public.projects WHERE id = %s",
                    (str(project_id),),
                )
        connection.close()


def _insert_version(document_id, sha256_hash, start_barrier):
    connection = _connect()
    try:
        with connection:
            with connection.cursor() as cursor:
                start_barrier.wait(timeout=10)
                cursor.execute(
                    """
                    INSERT INTO public.document_versions (
                        document_id, original_filename, storage_path, mime_type,
                        file_size, sha256_hash
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING version_number
                    """,
                    (
                        str(document_id),
                        "concurrent.pdf",
                        f"{document_id}/{uuid4()}.pdf",
                        "application/pdf",
                        1,
                        sha256_hash,
                    ),
                )
                version_number = cursor.fetchone()[0]
                time.sleep(0.1)
                return version_number
    finally:
        connection.close()


def test_concurrent_uploads_allocate_distinct_version_numbers(project_and_documents):
    _, document_ids = project_and_documents
    start_barrier = threading.Barrier(2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _insert_version,
                document_ids[0],
                f"{index:064x}",
                start_barrier,
            )
            for index in (1, 2)
        ]
        version_numbers = [future.result(timeout=20) for future in futures]

    assert sorted(version_numbers) == [1, 2]


def _insert_duplicate_hash(document_id, sha256_hash, start_barrier):
    connection = _connect()
    try:
        try:
            with connection:
                with connection.cursor() as cursor:
                    start_barrier.wait(timeout=10)
                    cursor.execute(
                        """
                        INSERT INTO public.document_versions (
                            document_id, original_filename, storage_path, mime_type,
                            file_size, sha256_hash
                        ) VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            str(document_id),
                            "duplicate.pdf",
                            f"{document_id}/{uuid4()}.pdf",
                            "application/pdf",
                            1,
                            sha256_hash,
                        ),
                    )
                    time.sleep(0.1)
            return "inserted"
        except UniqueViolation:
            return "duplicate"
    finally:
        connection.close()


def test_concurrent_duplicate_uploads_in_project_allow_only_one(project_and_documents):
    _, document_ids = project_and_documents
    start_barrier = threading.Barrier(2)
    sha256_hash = "b" * 64

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(
                _insert_duplicate_hash,
                document_id,
                sha256_hash,
                start_barrier,
            )
            for document_id in document_ids
        ]
        results = [future.result(timeout=20) for future in futures]

    assert sorted(results) == ["duplicate", "inserted"]
