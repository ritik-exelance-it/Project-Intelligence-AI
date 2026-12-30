-- Test suite for embedding jobs migration
-- Run these tests after applying the migration to verify correctness

BEGIN;

-- Setup: Create test data
SET search_path TO public, extensions;

-- Create test user
INSERT INTO profiles (id, email, full_name, is_active) VALUES
('00000000-0000-0000-0000-000000000001', 'test@example.com', 'Test User', true);

-- Create test project
INSERT INTO projects (id, name, slug, description, status, created_by) VALUES
('10000000-0000-0000-0000-000000000001', 'Test Project', 'test-project', 'Test', 'active', '00000000-0000-0000-0000-000000000001');

-- Create test document
INSERT INTO documents (id, project_id, title, status, uploaded_by, current_version_id) VALUES
('20000000-0000-0000-0000-000000000001', '10000000-0000-0000-0000-000000000001', 'Test Doc', 'uploaded', '00000000-0000-0000-0000-000000000001', NULL);

-- Create test document version
INSERT INTO document_versions (id, document_id, version_number, original_filename, storage_path, mime_type, file_size, status) VALUES
('30000000-0000-0000-0000-000000000001', '20000000-0000-0000-0000-000000000001', 1, 'test.pdf', 'test/test.pdf', 'application/pdf', 1000, 'uploaded');

-- Update document with current version
UPDATE documents SET current_version_id = '30000000-0000-0000-0000-000000000001' WHERE id = '20000000-0000-0000-0000-000000000001';

-- ============================================================================
-- Test 1: Trigger queues embed job on approval
-- ============================================================================
DO $$
DECLARE
    v_job_count INTEGER;
BEGIN
    -- Update version status to approved
    UPDATE document_versions SET status = 'approved_pending_index' WHERE id = '30000000-0000-0000-0000-000000000001';
    UPDATE documents SET status = 'approved_pending_index' WHERE id = '20000000-0000-0000-0000-000000000001';
    
    -- Insert approval (this should trigger queue_embed_job_on_approval)
    INSERT INTO document_approvals (document_version_id, reviewer_id, decision, reviewer_notes)
    VALUES ('30000000-0000-0000-0000-000000000001', '00000000-0000-0000-0000-000000000001', 'approved', 'Test approval');
    
    -- Check if embed job was created
    SELECT COUNT(*) INTO v_job_count
    FROM ingestion_jobs
    WHERE document_version_id = '30000000-0000-0000-0000-000000000001'
    AND job_type = 'embed'
    AND status = 'pending';
    
    IF v_job_count = 1 THEN
        RAISE NOTICE 'TEST 1 PASSED: Embed job queued on approval';
    ELSE
        RAISE EXCEPTION 'TEST 1 FAILED: Expected 1 embed job, found %', v_job_count;
    END IF;
END $$;

-- ============================================================================
-- Test 2: Unique index prevents duplicate active jobs
-- ============================================================================
DO $$
DECLARE
    v_insert_error BOOLEAN := FALSE;
BEGIN
    -- Try to insert another pending job for the same version
    BEGIN
        INSERT INTO ingestion_jobs (document_version_id, job_type, status, attempts)
        VALUES ('30000000-0000-0000-0000-000000000001', 'embed', 'pending', 0);
    EXCEPTION WHEN unique_violation THEN
        v_insert_error := TRUE;
    END;
    
    IF v_insert_error THEN
        RAISE NOTICE 'TEST 2 PASSED: Unique index prevents duplicate active jobs';
    ELSE
        RAISE EXCEPTION 'TEST 2 FAILED: Duplicate job was allowed';
    END IF;
END $$;

-- ============================================================================
-- Test 3: Retry function queues embed job for approved failed document
-- ============================================================================
DO $$
DECLARE
    v_result BOOLEAN;
    v_job_count INTEGER;
BEGIN
    -- Create a failed approved document
    INSERT INTO documents (id, project_id, title, status, uploaded_by, current_version_id) VALUES
    ('20000000-0000-0000-0000-000000000002', '10000000-0000-0000-0000-000000000001', 'Failed Doc', 'failed', '00000000-0000-0000-0000-000000000001', NULL);
    
    INSERT INTO document_versions (id, document_id, version_number, original_filename, storage_path, mime_type, file_size, status) VALUES
    ('30000000-0000-0000-0000-000000000002', '20000000-0000-0000-0000-000000000002', 1, 'failed.pdf', 'test/failed.pdf', 'application/pdf', 1000, 'failed');
    
    UPDATE documents SET current_version_id = '30000000-0000-0000-0000-000000000002' WHERE id = '20000000-0000-0000-0000-000000000002';
    
    -- Simulate that this was approved but embedding failed
    INSERT INTO document_approvals (document_version_id, reviewer_id, decision)
    VALUES ('30000000-0000-0000-0000-000000000002', '00000000-0000-0000-0000-000000000001', 'approved');
    
    -- Call retry function
    SELECT retry_document_ingestion('20000000-0000-0000-0000-000000000002') INTO v_result;
    
    -- Check if embed job was created
    SELECT COUNT(*) INTO v_job_count
    FROM ingestion_jobs
    WHERE document_version_id = '30000000-0000-0000-0000-000000000002'
    AND job_type = 'embed'
    AND status = 'pending';
    
    IF v_result AND v_job_count = 1 THEN
        RAISE NOTICE 'TEST 3 PASSED: Retry queues embed job for approved failed document';
    ELSE
        RAISE EXCEPTION 'TEST 3 FAILED: Retry result=%, job_count=%', v_result, v_job_count;
    END IF;
END $$;

-- ============================================================================
-- Test 4: replace_chunks_and_mark_indexed validates job state
-- ============================================================================
DO $$
DECLARE
    v_result BOOLEAN;
    v_job_id UUID;
BEGIN
    -- Create a test job in running state
    INSERT INTO ingestion_jobs (id, document_version_id, job_type, status, attempts, started_at)
    VALUES (
        '40000000-0000-0000-0000-000000000001',
        '30000000-0000-0000-0000-000000000001',
        'embed',
        'running',
        0,
        NOW()
    )
    ON CONFLICT DO NOTHING
    RETURNING id INTO v_job_id;
    
    -- Try to mark indexed with valid job
    SELECT replace_chunks_and_mark_indexed(
        '40000000-0000-0000-0000-000000000001',
        '30000000-0000-0000-0000-000000000001',
        '20000000-0000-0000-0000-000000000001',
        '[]'::jsonb
    ) INTO v_result;
    
    IF v_result THEN
        RAISE NOTICE 'TEST 4 PASSED: replace_chunks_and_mark_indexed succeeds with valid job';
    ELSE
        RAISE EXCEPTION 'TEST 4 FAILED: Function returned false with valid job';
    END IF;
END $$;

-- ============================================================================
-- Test 5: replace_chunks_and_mark_indexed rejects invalid job state
-- ============================================================================
DO $$
DECLARE
    v_result BOOLEAN;
BEGIN
    -- Try with non-existent job
    SELECT replace_chunks_and_mark_indexed(
        '99999999-9999-9999-9999-999999999999',
        '30000000-0000-0000-0000-000000000001',
        '20000000-0000-0000-0000-000000000001',
        '[]'::jsonb
    ) INTO v_result;
    
    IF NOT v_result THEN
        RAISE NOTICE 'TEST 5 PASSED: Function rejects non-existent job';
    ELSE
        RAISE EXCEPTION 'TEST 5 FAILED: Function accepted invalid job';
    END IF;
END $$;

-- ============================================================================
-- Test 6: mark_embedding_job_failed updates all statuses
-- ============================================================================
DO $$
DECLARE
    v_result BOOLEAN;
    v_doc_status VARCHAR(50);
    v_version_status VARCHAR(50);
BEGIN
    -- Create a test job
    INSERT INTO documents (id, project_id, title, status, uploaded_by, current_version_id) VALUES
    ('20000000-0000-0000-0000-000000000003', '10000000-0000-0000-0000-000000000001', 'Fail Test', 'approved_pending_index', '00000000-0000-0000-0000-000000000001', NULL);
    
    INSERT INTO document_versions (id, document_id, version_number, original_filename, storage_path, mime_type, file_size, status) VALUES
    ('30000000-0000-0000-0000-000000000003', '20000000-0000-0000-0000-000000000003', 1, 'fail.pdf', 'test/fail.pdf', 'application/pdf', 1000, 'approved_pending_index');
    
    UPDATE documents SET current_version_id = '30000000-0000-0000-0000-000000000003' WHERE id = '20000000-0000-0000-0000-000000000003';
    
    INSERT INTO ingestion_jobs (id, document_version_id, job_type, status, attempts, started_at)
    VALUES (
        '40000000-0000-0000-0000-000000000003',
        '30000000-0000-0000-0000-000000000003',
        'embed',
        'running',
        0,
        NOW()
    );
    
    -- Call mark_embedding_job_failed
    SELECT mark_embedding_job_failed(
        '40000000-0000-0000-0000-000000000003',
        '30000000-0000-0000-0000-000000000003',
        'Test error'
    ) INTO v_result;
    
    -- Check statuses
    SELECT status INTO v_doc_status FROM documents WHERE id = '20000000-0000-0000-0000-000000000003';
    SELECT status INTO v_version_status FROM document_versions WHERE id = '30000000-0000-0000-0000-000000000003';
    
    IF v_result AND v_doc_status = 'failed' AND v_version_status = 'failed' THEN
        RAISE NOTICE 'TEST 6 PASSED: mark_embedding_job_failed updates all statuses';
    ELSE
        RAISE EXCEPTION 'TEST 6 FAILED: result=%, doc_status=%, version_status=%', v_result, v_doc_status, v_version_status;
    END IF;
END $$;

-- ============================================================================
-- Test 7: Functions have correct grants and search_path
-- ============================================================================
DO $$
DECLARE
    v_prosecdef BOOLEAN;
    v_proconfig TEXT;
BEGIN
    -- Check queue_embed_job_on_approval
    SELECT prosecdef, proconfig::TEXT INTO v_prosecdef, v_proconfig
    FROM pg_proc
    WHERE proname = 'queue_embed_job_on_approval';
    
    IF v_prosecdef AND v_proconfig LIKE '%search_path%' THEN
        RAISE NOTICE 'TEST 7 PASSED: Functions have SECURITY DEFINER and fixed search_path';
    ELSE
        RAISE EXCEPTION 'TEST 7 FAILED: Function missing security attributes';
    END IF;
END $$;

-- Cleanup
ROLLBACK;

-- Summary
SELECT 'ALL TESTS COMPLETED - Check output for PASSED/FAILED messages' AS test_summary;
