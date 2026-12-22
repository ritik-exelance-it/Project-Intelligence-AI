BEGIN;

CREATE EXTENSION IF NOT EXISTS pgtap WITH SCHEMA extensions;
SET LOCAL search_path = public, extensions;

SELECT plan(9);

SELECT ok(
    EXISTS (
        SELECT 1
        FROM storage.buckets
        WHERE id = 'documents' AND public = false
    ),
    'documents Storage bucket is private'
);
SELECT ok(
    to_regclass('public.uq_document_versions_document_version_number') IS NOT NULL,
    'document version uniqueness index exists'
);
SELECT ok(
    to_regclass('public.uq_document_versions_project_sha256_hash') IS NOT NULL,
    'project hash uniqueness index exists'
);

CREATE TEMP TABLE batch3_document_test_ids (
    project_id UUID,
    first_document_id UUID,
    second_document_id UUID
) ON COMMIT DROP;

WITH new_project AS (
    INSERT INTO public.projects (name, slug)
    VALUES ('Batch 3 versioning test', 'batch3-' || gen_random_uuid()::text)
    RETURNING id
),
first_document AS (
    INSERT INTO public.documents (project_id, title)
    SELECT id, 'Batch 3 first document' FROM new_project
    RETURNING id
),
second_document AS (
    INSERT INTO public.documents (project_id, title)
    SELECT id, 'Batch 3 second document' FROM new_project
    RETURNING id
)
INSERT INTO batch3_document_test_ids
SELECT new_project.id, first_document.id, second_document.id
FROM new_project, first_document, second_document;

INSERT INTO public.document_versions (
    document_id, original_filename, storage_path, mime_type, file_size, sha256_hash
)
SELECT first_document_id, 'first.pdf', 'batch3/first.pdf', 'application/pdf', 1, repeat('a', 64)
FROM batch3_document_test_ids;

SELECT is(
    (
        SELECT version_number
        FROM public.document_versions
        WHERE storage_path = 'batch3/first.pdf'
    ),
    1,
    'first version receives number one'
);
SELECT is(
    (
        SELECT project_id
        FROM public.document_versions
        WHERE storage_path = 'batch3/first.pdf'
    ),
    (SELECT project_id FROM batch3_document_test_ids),
    'version project is assigned from its document'
);

INSERT INTO public.document_versions (
    document_id, original_filename, storage_path, mime_type, file_size, sha256_hash
)
SELECT first_document_id, 'second.pdf', 'batch3/second.pdf', 'application/pdf', 1, repeat('b', 64)
FROM batch3_document_test_ids;

SELECT is(
    (
        SELECT version_number
        FROM public.document_versions
        WHERE storage_path = 'batch3/second.pdf'
    ),
    2,
    'next version receives number two'
);
SELECT is(
    (
        SELECT last_version_number
        FROM public.documents
        WHERE id = (SELECT first_document_id FROM batch3_document_test_ids)
    ),
    2,
    'document counter tracks committed versions'
);

SELECT throws_ok(
    $$
    INSERT INTO public.document_versions (
        document_id, original_filename, storage_path, mime_type, file_size, sha256_hash
    )
    SELECT second_document_id, 'duplicate.pdf', 'batch3/duplicate.pdf',
           'application/pdf', 1, repeat('a', 64)
    FROM batch3_document_test_ids
    $$,
    '23505',
    NULL,
    'same content cannot be added twice to one project'
);
SELECT is(
    (
        SELECT last_version_number
        FROM public.documents
        WHERE id = (SELECT second_document_id FROM batch3_document_test_ids)
    ),
    0,
    'rejected duplicate does not consume a version number'
);

SELECT * FROM finish();
ROLLBACK;
