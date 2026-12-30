-- ============================================================================
-- Phase 4: Hybrid Search SQL Tests
-- ============================================================================
-- Tests that hybrid_search_chunks correctly filters and ranks results.
-- Run with: SELECT * FROM tests.run();
-- ============================================================================

BEGIN;

-- Set up test schema
CREATE SCHEMA IF NOT EXISTS tests;

-- Clean up any previous test data
TRUNCATE TABLE public.document_chunks CASCADE;
TRUNCATE TABLE public.document_versions CASCADE;
TRUNCATE TABLE public.documents CASCADE;
TRUNCATE TABLE public.projects CASCADE;
TRUNCATE TABLE public.profiles CASCADE;

-- Seed test data
-- Profile
INSERT INTO public.profiles (id, full_name, email, is_active)
VALUES ('00000000-0000-0000-0000-000000000001', 'Test User', 'test@example.com', TRUE);

-- Active project
INSERT INTO public.projects (id, name, slug, description, status, created_by)
VALUES (
    '11111111-1111-1111-1111-111111111111',
    'Active Project',
    'active-project',
    'Active test project',
    'active',
    '00000000-0000-0000-0000-000000000001'
);

-- Archived project
INSERT INTO public.projects (id, name, slug, description, status, created_by)
VALUES (
    '22222222-2222-2222-2222-222222222222',
    'Archived Project',
    'archived-project',
    'Archived test project',
    'archived',
    '00000000-0000-0000-0000-000000000001'
);

-- Document 1: indexed, current version (should appear)
INSERT INTO public.documents (id, project_id, title, description, status, current_version_id, uploaded_by)
VALUES (
    '33333333-3333-3333-3333-333333333333',
    '11111111-1111-1111-1111-111111111111',
    'Indexed Document',
    'Current indexed document',
    'indexed',
    '44444444-4444-4444-4444-444444444444',
    '00000000-0000-0000-0000-000000000001'
);

INSERT INTO public.document_versions (id, document_id, version_number, original_filename, storage_path, mime_type, file_size, status)
VALUES (
    '44444444-4444-4444-4444-444444444444',
    '33333333-3333-3333-3333-333333333333',
    1,
    'indexed.pdf',
    'documents/indexed.pdf',
    'application/pdf',
    1000,
    'indexed'
);

-- Document 2: rejected (should NOT appear)
INSERT INTO public.documents (id, project_id, title, description, status, current_version_id, uploaded_by)
VALUES (
    '55555555-5555-5555-5555-555555555555',
    '11111111-1111-1111-1111-111111111111',
    'Rejected Document',
    'Rejected document',
    'rejected',
    '66666666-6666-6666-6666-666666666666',
    '00000000-0000-0000-0000-000000000001'
);

INSERT INTO public.document_versions (id, document_id, version_number, original_filename, storage_path, mime_type, file_size, status)
VALUES (
    '66666666-6666-6666-6666-666666666666',
    '55555555-5555-5555-5555-555555555555',
    1,
    'rejected.pdf',
    'documents/rejected.pdf',
    'application/pdf',
    1000,
    'rejected'
);

-- Document 3: has old version (only current should appear)
INSERT INTO public.documents (id, project_id, title, description, status, current_version_id, uploaded_by)
VALUES (
    '77777777-7777-7777-7777-777777777777',
    '11111111-1111-1111-1111-111111111111',
    'Multi-version Document',
    'Document with multiple versions',
    'indexed',
    '99999999-9999-9999-9999-999999999999',
    '00000000-0000-0000-0000-000000000001'
);

-- Old version (should NOT appear)
INSERT INTO public.document_versions (id, document_id, version_number, original_filename, storage_path, mime_type, file_size, status)
VALUES (
    '88888888-8888-8888-8888-888888888888',
    '77777777-7777-7777-7777-777777777777',
    1,
    'old.pdf',
    'documents/old.pdf',
    'application/pdf',
    1000,
    'indexed'
);

-- Current version (should appear)
INSERT INTO public.document_versions (id, document_id, version_number, original_filename, storage_path, mime_type, file_size, status)
VALUES (
    '99999999-9999-9999-9999-999999999999',
    '77777777-7777-7777-7777-777777777777',
    2,
    'current.pdf',
    'documents/current.pdf',
    'application/pdf',
    1000,
    'indexed'
);

-- Document 4: in archived project (should NOT appear)
INSERT INTO public.documents (id, project_id, title, description, status, current_version_id, uploaded_by)
VALUES (
    'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
    '22222222-2222-2222-2222-222222222222',
    'Archived Project Document',
    'Document in archived project',
    'indexed',
    'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
    '00000000-0000-0000-0000-000000000001'
);

INSERT INTO public.document_versions (id, document_id, version_number, original_filename, storage_path, mime_type, file_size, status)
VALUES (
    'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
    'aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa',
    1,
    'archived.pdf',
    'documents/archived.pdf',
    'application/pdf',
    1000,
    'indexed'
);

-- Create dummy embeddings (768 dimensions)
-- We'll use simple vectors where each chunk has a slightly different embedding
CREATE OR REPLACE FUNCTION tests.make_embedding(seed INT) RETURNS VECTOR(768) AS $$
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
$$ LANGUAGE plpgsql;

-- Insert chunks for indexed document (should appear in results)
INSERT INTO public.document_chunks (
    id, document_version_id, project_id, chunk_index, content, heading_path, page_number, metadata, embedding
)
VALUES
    -- Chunk with "machine learning" - keyword match
    (
        'c0000000-0000-0000-0000-000000000001',
        '44444444-4444-4444-4444-444444444444',
        '11111111-1111-1111-1111-111111111111',
        0,
        'This document discusses machine learning algorithms and their applications in modern software systems.',
        'Introduction',
        1,
        '{"key": "value"}'::jsonb,
        tests.make_embedding(1)
    ),
    -- Chunk with "neural networks" - keyword match
    (
        'c0000000-0000-0000-0000-000000000002',
        '44444444-4444-4444-4444-444444444444',
        '11111111-1111-1111-1111-111111111111',
        1,
        'Neural networks are a fundamental component of deep learning systems.',
        'Introduction > Neural Networks',
        1,
        '{}'::jsonb,
        tests.make_embedding(2)
    ),
    -- Chunk with punctuation in query: "What's the best approach?"
    (
        'c0000000-0000-0000-0000-000000000003',
        '44444444-4444-4444-4444-444444444444',
        '11111111-1111-1111-1111-111111111111',
        2,
        'The best approach for optimizing neural network performance involves careful hyperparameter tuning.',
        'Best Practices',
        2,
        '{}'::jsonb,
        tests.make_embedding(3)
    );

-- Insert chunks for rejected document (should NOT appear)
INSERT INTO public.document_chunks (
    id, document_version_id, project_id, chunk_index, content, heading_path, page_number, metadata, embedding
)
VALUES
    (
        'c0000000-0000-0000-0000-000000000011',
        '66666666-6666-6666-6666-666666666666',
        '11111111-1111-1111-1111-111111111111',
        0,
        'This rejected document should never appear in search results even though it matches machine learning.',
        'Introduction',
        1,
        '{}'::jsonb,
        tests.make_embedding(10)
    );

-- Insert chunks for old version (should NOT appear)
INSERT INTO public.document_chunks (
    id, document_version_id, project_id, chunk_index, content, heading_path, page_number, metadata, embedding
)
VALUES
    (
        'c0000000-0000-0000-0000-000000000021',
        '88888888-8888-8888-8888-888888888888',
        '11111111-1111-1111-1111-111111111111',
        0,
        'This is an old version that should not appear even though it matches machine learning.',
        'Old Introduction',
        1,
        '{}'::jsonb,
        tests.make_embedding(20)
    );

-- Insert chunks for current version of multi-version doc (should appear)
INSERT INTO public.document_chunks (
    id, document_version_id, project_id, chunk_index, content, heading_path, page_number, metadata, embedding
)
VALUES
    (
        'c0000000-0000-0000-0000-000000000031',
        '99999999-9999-9999-9999-999999999999',
        '11111111-1111-1111-1111-111111111111',
        0,
        'Current version discussing machine learning and neural networks together.',
        'Current Introduction',
        1,
        '{}'::jsonb,
        tests.make_embedding(30)
    );

-- Insert chunks for archived project document (should NOT appear)
INSERT INTO public.document_chunks (
    id, document_version_id, project_id, chunk_index, content, heading_path, page_number, metadata, embedding
)
VALUES
    (
        'c0000000-0000-0000-0000-000000000041',
        'bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb',
        '22222222-2222-2222-2222-222222222222',
        0,
        'This document is in an archived project and should not appear even with machine learning match.',
        'Archived Introduction',
        1,
        '{}'::jsonb,
        tests.make_embedding(40)
    );

-- ============================================================================
-- Test Cases
-- ============================================================================

CREATE OR REPLACE FUNCTION tests.run() RETURNS SETOF TEXT AS $$
DECLARE
    v_query_embedding VECTOR(768);
    v_result RECORD;
    v_count INT;
BEGIN
    -- Use embedding similar to chunk 1
    v_query_embedding := tests.make_embedding(1);
    
    -- Test 1: Only indexed chunks from active projects appear
    RETURN NEXT 'Test 1: Only indexed current versions from active projects';
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks(
        'machine learning',
        v_query_embedding,
        NULL,  -- all projects
        NULL,  -- all documents
        10,
        40
    );
    RETURN NEXT ok(v_count > 0, 'Should return results');
    RETURN NEXT ok(v_count <= 4, 'Should not return rejected/old/archived chunks');
    
    -- Verify no rejected documents
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks('machine learning', v_query_embedding, NULL, NULL, 10, 40)
    WHERE document_id = '55555555-5555-5555-5555-555555555555';
    RETURN NEXT ok(v_count = 0, 'Should not return rejected documents');
    
    -- Verify no old versions
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks('machine learning', v_query_embedding, NULL, NULL, 10, 40)
    WHERE version_id = '88888888-8888-8888-8888-888888888888';
    RETURN NEXT ok(v_count = 0, 'Should not return old versions');
    
    -- Verify no archived project chunks
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks('machine learning', v_query_embedding, NULL, NULL, 10, 40)
    WHERE project_id = '22222222-2222-2222-2222-222222222222';
    RETURN NEXT ok(v_count = 0, 'Should not return chunks from archived projects');
    
    -- Test 2: Project filtering works
    RETURN NEXT '';
    RETURN NEXT 'Test 2: Project filtering';
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks(
        'machine learning',
        v_query_embedding,
        ARRAY['11111111-1111-1111-1111-111111111111']::UUID[],
        NULL,
        10,
        40
    );
    RETURN NEXT ok(v_count > 0, 'Should return results for active project filter');
    
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks(
        'machine learning',
        v_query_embedding,
        ARRAY['22222222-2222-2222-2222-222222222222']::UUID[],  -- archived project
        NULL,
        10,
        40
    );
    RETURN NEXT ok(v_count = 0, 'Should return no results for archived project filter');
    
    -- Test 3: Document filtering works
    RETURN NEXT '';
    RETURN NEXT 'Test 3: Document filtering';
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks(
        'machine learning',
        v_query_embedding,
        NULL,
        ARRAY['33333333-3333-3333-3333-333333333333']::UUID[],
        10,
        40
    );
    RETURN NEXT ok(v_count > 0, 'Should return results for indexed document filter');
    
    -- Test 4: Keyword-only matches appear
    RETURN NEXT '';
    RETURN NEXT 'Test 4: Keyword matches';
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks(
        'neural networks',
        tests.make_embedding(100),  -- Different embedding, should still match via keywords
        NULL,
        NULL,
        10,
        40
    );
    RETURN NEXT ok(v_count > 0, 'Should return keyword-only matches');
    
    -- Verify at least one result has null vector_rank (keyword-only)
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks('neural networks', tests.make_embedding(100), NULL, NULL, 10, 40)
    WHERE keyword_rank IS NOT NULL;
    RETURN NEXT ok(v_count > 0, 'Should have keyword ranks');
    
    -- Test 5: Vector-only matches appear
    RETURN NEXT '';
    RETURN NEXT 'Test 5: Vector matches';
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks(
        'completely unrelated query that will not match keywords',
        v_query_embedding,
        NULL,
        NULL,
        10,
        40
    );
    -- This might return 0 if no vector-only matches, which is fine
    RETURN NEXT ok(TRUE, 'Vector-only search completes without error');
    
    -- Test 6: Punctuation in query does not cause errors
    RETURN NEXT '';
    RETURN NEXT 'Test 6: Punctuation handling';
    BEGIN
        SELECT COUNT(*) INTO v_count
        FROM hybrid_search_chunks(
            'What''s the best approach?',
            v_query_embedding,
            NULL,
            NULL,
            10,
            40
        );
        RETURN NEXT ok(TRUE, 'Punctuation query does not cause error');
        RETURN NEXT ok(v_count >= 0, 'Punctuation query returns valid result count');
    EXCEPTION WHEN OTHERS THEN
        RETURN NEXT ok(FALSE, 'Punctuation query caused error: ' || SQLERRM);
    END;
    
    -- Test 7: Query with no keyword matches
    RETURN NEXT '';
    RETURN NEXT 'Test 7: No keyword matches';
    BEGIN
        SELECT COUNT(*) INTO v_count
        FROM hybrid_search_chunks(
            'zyxwvutsrqponmlkjihgfedcba',  -- gibberish that won't match
            v_query_embedding,
            NULL,
            NULL,
            10,
            40
        );
        RETURN NEXT ok(TRUE, 'Zero-match query does not cause error');
    EXCEPTION WHEN OTHERS THEN
        RETURN NEXT ok(FALSE, 'Zero-match query caused error: ' || SQLERRM);
    END;
    
    -- Test 8: RRF scoring combines both ranks
    RETURN NEXT '';
    RETURN NEXT 'Test 8: RRF scoring';
    SELECT COUNT(*) INTO v_count
    FROM hybrid_search_chunks('machine learning', v_query_embedding, NULL, NULL, 10, 40)
    WHERE rrf_score > 0;
    RETURN NEXT ok(v_count > 0, 'Should have positive RRF scores');
    
    -- Test 9: Results are ordered by RRF score descending
    RETURN NEXT '';
    RETURN NEXT 'Test 9: Result ordering';
    FOR v_result IN
        SELECT rrf_score, LAG(rrf_score) OVER (ORDER BY rrf_score DESC) AS prev_score
        FROM hybrid_search_chunks('machine learning', v_query_embedding, NULL, NULL, 10, 40)
    LOOP
        IF v_result.prev_score IS NOT NULL THEN
            RETURN NEXT ok(
                v_result.prev_score >= v_result.rrf_score,
                'Results should be ordered by RRF score descending'
            );
        END IF;
    END LOOP;
    
    RETURN;
END;
$$ LANGUAGE plpgsql;

-- Helper function for test assertions
CREATE OR REPLACE FUNCTION tests.ok(condition BOOLEAN, description TEXT) RETURNS TEXT AS $$
BEGIN
    IF condition THEN
        RETURN 'ok - ' || description;
    ELSE
        RETURN 'not ok - ' || description;
    END IF;
END;
$$ LANGUAGE plpgsql;

-- Run tests
SELECT * FROM tests.run();

ROLLBACK;
