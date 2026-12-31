BEGIN;

CREATE EXTENSION IF NOT EXISTS pgtap WITH SCHEMA extensions;
CREATE SCHEMA IF NOT EXISTS tests;
SET LOCAL search_path = public, extensions;

SELECT plan(20);

TRUNCATE TABLE public.document_chunks CASCADE;
TRUNCATE TABLE public.document_versions CASCADE;
TRUNCATE TABLE public.documents CASCADE;
TRUNCATE TABLE public.projects CASCADE;
TRUNCATE TABLE public.profiles CASCADE;

INSERT INTO auth.users (id, email, aud, role, email_confirmed_at)
VALUES (
    '00000000-0000-0000-0000-000000000001',
    'test@example.com',
    'authenticated',
    'authenticated',
    NOW()
)
ON CONFLICT (id) DO UPDATE SET email = EXCLUDED.email;

UPDATE public.profiles
SET full_name = 'Test User', email = 'test@example.com', is_active = TRUE
WHERE id = '00000000-0000-0000-0000-000000000001';

INSERT INTO public.projects (id, name, slug, description, status, created_by)
VALUES
(
    '11111111-1111-1111-1111-111111111111',
    'Active Project',
    'active-project',
    'Active test project',
    'active',
    '00000000-0000-0000-0000-000000000001'
),
(
    '22222222-2222-2222-2222-222222222222',
    'Archived Project',
    'archived-project',
    'Archived test project',
    'archived',
    '00000000-0000-0000-0000-000000000001'
);

INSERT INTO public.documents (
    id, project_id, title, description, status, uploaded_by
)
VALUES
(
    '33333333-3333-3333-3333-333333333333',
    '11111111-1111-1111-1111-111111111111',
    'Indexed Document',
    'Current indexed document',
    'indexed',
    '00000000-0000-0000-0000-000000000001'
),
(
    '55555555-5555-5555-5555-555555555555',
    '11111111-1111-1111-1111-111111111111',
    'Rejected Document',
    'Rejected document',
    'rejected',
    '00000000-0000-0000-0000-000000000001'
),
(
    '77777777-7777-7777-7777-777777777777',
    '11111111-1111-1111-1111-111111111111',
    'Multi-version Document',
    'Document with multiple versions',
    'indexed',
    '00000000-0000-0000-0000-000000000001'
),
(
    'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
    '22222222-2222-2222-2222-222222222222',
    'Archived Project Document',
    'Document in archived project',
    'indexed',
    '00000000-0000-0000-0000-000000000001'
);

INSERT INTO public.document_versions (
    id, document_id, version_number, original_filename, storage_path,
    mime_type, file_size, status
)
VALUES
(
    '44444444-4444-4444-4444-444444444444',
    '33333333-3333-3333-3333-333333333333',
    1, 'indexed.pdf', 'documents/indexed.pdf',
    'application/pdf', 1000, 'indexed'
),
(
    '66666666-6666-6666-6666-666666666666',
    '55555555-5555-5555-5555-555555555555',
    1, 'rejected.pdf', 'documents/rejected.pdf',
    'application/pdf', 1000, 'rejected'
),
(
    '88888888-8888-8888-8888-888888888888',
    '77777777-7777-7777-7777-777777777777',
    1, 'old.pdf', 'documents/old.pdf',
    'application/pdf', 1000, 'indexed'
),
(
    '99999999-9999-9999-9999-999999999999',
    '77777777-7777-7777-7777-777777777777',
    2, 'current.pdf', 'documents/current.pdf',
    'application/pdf', 1000, 'indexed'
),
(
    'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
    'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
    1, 'archived.pdf', 'documents/archived.pdf',
    'application/pdf', 1000, 'indexed'
);

UPDATE public.documents
SET current_version_id = CASE id
    WHEN '33333333-3333-3333-3333-333333333333'
        THEN '44444444-4444-4444-4444-444444444444'::UUID
    WHEN '55555555-5555-5555-5555-555555555555'
        THEN '66666666-6666-6666-6666-666666666666'::UUID
    WHEN '77777777-7777-7777-7777-777777777777'
        THEN '99999999-9999-9999-9999-999999999999'::UUID
    WHEN 'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
        THEN 'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb'::UUID
END
WHERE id IN (
    '33333333-3333-3333-3333-333333333333',
    '55555555-5555-5555-5555-555555555555',
    '77777777-7777-7777-7777-777777777777',
    'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa'
);

CREATE OR REPLACE FUNCTION tests.make_embedding(seed INT)
RETURNS VECTOR(768)
LANGUAGE plpgsql
AS $$
DECLARE
    result FLOAT8[];
    i INT;
BEGIN
    result := ARRAY[]::FLOAT8[];
    FOR i IN 1..768 LOOP
        result := array_append(result, (seed + i)::FLOAT8 / 1000.0);
    END LOOP;
    RETURN result::VECTOR(768);
END;
$$;

INSERT INTO public.document_chunks (
    id, document_version_id, project_id, chunk_index, content,
    heading_path, page_number, metadata, embedding
)
VALUES
(
    'c0000000-0000-0000-0000-000000000001',
    '44444444-4444-4444-4444-444444444444',
    '11111111-1111-1111-1111-111111111111',
    0,
    'This document discusses machine learning algorithms and their applications in modern software systems.',
    'Introduction', 1, '{"key":"value"}'::JSONB,
    tests.make_embedding(1)
),
(
    'c0000000-0000-0000-0000-000000000002',
    '44444444-4444-4444-4444-444444444444',
    '11111111-1111-1111-1111-111111111111',
    1,
    'Neural networks are a fundamental component of deep learning systems.',
    'Introduction > Neural Networks', 1, '{}'::JSONB,
    tests.make_embedding(2)
),
(
    'c0000000-0000-0000-0000-000000000003',
    '44444444-4444-4444-4444-444444444444',
    '11111111-1111-1111-1111-111111111111',
    2,
    'The best approach for optimizing neural network performance involves careful hyperparameter tuning.',
    'Best Practices', 2, '{}'::JSONB,
    tests.make_embedding(3)
),
(
    'c0000000-0000-0000-0000-000000000011',
    '66666666-6666-6666-6666-666666666666',
    '11111111-1111-1111-1111-111111111111',
    0,
    'This rejected document should never appear in search results even though it matches machine learning.',
    'Introduction', 1, '{}'::JSONB,
    tests.make_embedding(10)
),
(
    'c0000000-0000-0000-0000-000000000021',
    '88888888-8888-8888-8888-888888888888',
    '11111111-1111-1111-1111-111111111111',
    0,
    'This is an old version that should not appear even though it matches machine learning.',
    'Old Introduction', 1, '{}'::JSONB,
    tests.make_embedding(20)
),
(
    'c0000000-0000-0000-0000-000000000031',
    '99999999-9999-9999-9999-999999999999',
    '11111111-1111-1111-1111-111111111111',
    0,
    'Current version discussing machine learning and neural networks together.',
    'Current Introduction', 1, '{}'::JSONB,
    tests.make_embedding(30)
),
(
    'c0000000-0000-0000-0000-000000000041',
    'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
    '22222222-2222-2222-2222-222222222222',
    0,
    'This document is in an archived project and should not appear even with machine learning match.',
    'Archived Introduction', 1, '{}'::JSONB,
    tests.make_embedding(40)
);

SELECT ok(
    (
        SELECT COUNT(*) > 0
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
    ),
    'indexed current versions from active projects return results'
);
SELECT ok(
    (
        SELECT COUNT(*) <= 4
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
    ),
    'rejected, old, and archived chunks are excluded'
);
SELECT is(
    (
        SELECT COUNT(*)
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
        WHERE document_id = '55555555-5555-5555-5555-555555555555'
    ),
    0::BIGINT,
    'rejected document does not appear'
);
SELECT is(
    (
        SELECT COUNT(*)
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
        WHERE version_id = '88888888-8888-8888-8888-888888888888'
    ),
    0::BIGINT,
    'old version does not appear'
);
SELECT is(
    (
        SELECT COUNT(*)
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
        WHERE project_id = '22222222-2222-2222-2222-222222222222'
    ),
    0::BIGINT,
    'archived project chunk does not appear'
);
SELECT ok(
    (
        SELECT COUNT(*) > 0
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            ARRAY['11111111-1111-1111-1111-111111111111']::UUID[],
            NULL, 10, 40
        )
    ),
    'active project filter returns results'
);
SELECT is(
    (
        SELECT COUNT(*)
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            ARRAY['22222222-2222-2222-2222-222222222222']::UUID[],
            NULL, 10, 40
        )
    ),
    0::BIGINT,
    'archived project filter returns no results'
);
SELECT is(
    (
        SELECT COUNT(*)
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            ARRAY[]::UUID[], NULL, 10, 40
        )
    ),
    0::BIGINT,
    'empty project filter returns no results'
);
SELECT ok(
    (
        SELECT COUNT(*) > 0
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL,
            ARRAY['33333333-3333-3333-3333-333333333333']::UUID[],
            10, 40
        )
    ),
    'document filter returns indexed document results'
);
SELECT is(
    (
        SELECT COUNT(*)
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, ARRAY[]::UUID[], 10, 40
        )
    ),
    0::BIGINT,
    'empty document filter returns no results'
);
SELECT ok(
    (
        SELECT COUNT(*) > 0
        FROM hybrid_search_chunks(
            'neural networks', tests.make_embedding(100),
            NULL, NULL, 10, 40
        )
    ),
    'keyword-only matches return results'
);
SELECT ok(
    (
        SELECT COUNT(*) > 0
        FROM hybrid_search_chunks(
            'neural networks', tests.make_embedding(100),
            NULL, NULL, 10, 40
        )
        WHERE keyword_rank IS NOT NULL
    ),
    'keyword-only matches receive keyword ranks'
);
SELECT ok(
    (
        SELECT COUNT(*) = 4
        FROM hybrid_search_chunks(
            'completely unrelated query that will not match keywords',
            tests.make_embedding(1), NULL, NULL, 10, 40
        )
        WHERE vector_rank IS NOT NULL
          AND keyword_rank IS NULL
    ),
    'vector-only search returns four vector-ranked results'
);
SELECT ok(
    (
        SELECT COUNT(*) > 0
        FROM hybrid_search_chunks(
            'What''s the best approach?', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
        WHERE content ILIKE '%best approach%'
    ),
    'punctuation query finds the best-approach chunk'
);
SELECT ok(
    (
        SELECT COUNT(*) = 4
        FROM hybrid_search_chunks(
            'zyxwvutsrqponmlkjihgfedcba', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
        WHERE vector_rank IS NOT NULL
          AND keyword_rank IS NULL
    ),
    'zero-match query returns four vector-only results'
);
SELECT ok(
    (
        SELECT COUNT(*) > 0
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
        WHERE rrf_score > 0
    ),
    'RRF scores are positive'
);
SELECT is(
    (
        SELECT COUNT(*)
        FROM (
            SELECT rrf_score,
                LAG(rrf_score) OVER (ORDER BY rrf_score DESC) AS previous_score
            FROM hybrid_search_chunks(
                'machine learning', tests.make_embedding(1),
                NULL, NULL, 10, 40
            )
        ) ordered
        WHERE previous_score IS NOT NULL
          AND previous_score < rrf_score
    ),
    0::BIGINT,
    'results are ordered by RRF score descending'
);
SELECT is(
    (
        SELECT pg_typeof(rrf_score)::TEXT
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
        LIMIT 1
    ),
    'double precision',
    'RRF score is returned as double precision'
);
SELECT is(
    (
        SELECT COUNT(*)
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
        WHERE vector_rank IS NOT NULL AND keyword_rank IS NOT NULL
    ) > 0,
    TRUE,
    'hybrid matches receive both vector and keyword ranks'
);
SELECT is(
    (
        SELECT COUNT(*)
        FROM hybrid_search_chunks(
            'machine learning', tests.make_embedding(1),
            NULL, NULL, 10, 40
        )
        WHERE document_id = '33333333-3333-3333-3333-333333333333'
          AND version_id = '44444444-4444-4444-4444-444444444444'
    ) > 0,
    TRUE,
    'current indexed document version appears'
);

SELECT finish();

ROLLBACK;
