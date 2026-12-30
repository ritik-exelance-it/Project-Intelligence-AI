-- Migration: Embedding Jobs Infrastructure
-- Creates triggers, functions, and indexes for the embedding worker pipeline

-- Set search path for all functions in this migration
SET search_path TO public, extensions;

-- ============================================================================
-- 1. Add unique index: one pending/running embed job per version
-- ============================================================================

CREATE UNIQUE INDEX idx_ingestion_jobs_embed_active_version
ON ingestion_jobs (document_version_id)
WHERE job_type = 'embed' AND status IN ('pending', 'running');

COMMENT ON INDEX idx_ingestion_jobs_embed_active_version IS
'Ensures only one active (pending or running) embed job exists per document version';


-- ============================================================================
-- 2. Trigger: Queue embed job on document approval
-- ============================================================================

CREATE OR REPLACE FUNCTION queue_embed_job_on_approval()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
BEGIN
    -- Only queue if approval decision is 'approved'
    IF NEW.decision = 'approved' THEN
        -- Get the document_id and current_version_id
        DECLARE
            v_document_id UUID;
            v_current_version_id UUID;
        BEGIN
            SELECT document_id INTO v_document_id
            FROM document_versions
            WHERE id = NEW.document_version_id;
            
            SELECT current_version_id INTO v_current_version_id
            FROM documents
            WHERE id = v_document_id;
            
            -- Only queue if this is the current version
            IF v_current_version_id = NEW.document_version_id THEN
                -- Insert embed job (may fail silently if unique constraint violated)
                INSERT INTO ingestion_jobs (
                    document_version_id,
                    job_type,
                    status,
                    attempts,
                    created_at
                )
                VALUES (
                    NEW.document_version_id,
                    'embed',
                    'pending',
                    0,
                    NOW()
                )
                ON CONFLICT DO NOTHING;  -- Ignore if active job already exists
                
                -- Update document version status
                UPDATE document_versions
                SET status = 'approved_pending_index'
                WHERE id = NEW.document_version_id;
                
                -- Update document status
                UPDATE documents
                SET status = 'approved_pending_index'
                WHERE id = v_document_id;
            END IF;
        END;
    END IF;
    
    RETURN NEW;
END;
$$;

GRANT EXECUTE ON FUNCTION queue_embed_job_on_approval() TO service_role;

-- Create trigger
CREATE TRIGGER trigger_queue_embed_on_approval
    AFTER INSERT ON document_approvals
    FOR EACH ROW
    EXECUTE FUNCTION queue_embed_job_on_approval();


-- ============================================================================
-- 3. Backfill: Queue embed jobs for already-approved documents
-- ============================================================================

-- Queue jobs for documents that are approved but not yet indexed
-- Only for current versions
INSERT INTO ingestion_jobs (
    document_version_id,
    job_type,
    status,
    attempts,
    created_at
)
SELECT 
    d.current_version_id,
    'embed',
    'pending',
    0,
    NOW()
FROM documents d
INNER JOIN document_versions dv ON dv.id = d.current_version_id
WHERE 
    d.status = 'approved_pending_index'
    AND dv.status = 'approved_pending_index'
    AND d.current_version_id IS NOT NULL
    -- Exclude if active embed job already exists
    AND NOT EXISTS (
        SELECT 1 FROM ingestion_jobs ij
        WHERE ij.document_version_id = d.current_version_id
        AND ij.job_type = 'embed'
        AND ij.status IN ('pending', 'running')
    )
ON CONFLICT DO NOTHING;


-- ============================================================================
-- 4. Function: Atomically replace chunks and mark indexed
-- ============================================================================

CREATE OR REPLACE FUNCTION replace_chunks_and_mark_indexed(
    p_job_id UUID,
    p_document_version_id UUID,
    p_document_id UUID,
    p_chunks JSONB
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_job_status VARCHAR(50);
    v_version_status VARCHAR(50);
    v_current_version_id UUID;
    v_chunk JSONB;
BEGIN
    -- 1. Verify job is still running
    SELECT status INTO v_job_status
    FROM ingestion_jobs
    WHERE id = p_job_id
    FOR UPDATE;
    
    IF v_job_status IS NULL THEN
        RAISE NOTICE 'Job % not found', p_job_id;
        RETURN FALSE;
    END IF;
    
    IF v_job_status != 'running' THEN
        RAISE NOTICE 'Job % is not running (status: %)', p_job_id, v_job_status;
        RETURN FALSE;
    END IF;
    
    -- 2. Verify version is still current and approved
    SELECT dv.status, d.current_version_id
    INTO v_version_status, v_current_version_id
    FROM document_versions dv
    INNER JOIN documents d ON d.id = dv.document_id
    WHERE dv.id = p_document_version_id
    FOR UPDATE OF dv, d;
    
    IF v_version_status IS NULL THEN
        RAISE NOTICE 'Version % not found', p_document_version_id;
        RETURN FALSE;
    END IF;
    
    IF v_current_version_id != p_document_version_id THEN
        RAISE NOTICE 'Version % is no longer current', p_document_version_id;
        RETURN FALSE;
    END IF;
    
    IF v_version_status NOT IN ('approved_pending_index', 'indexing') THEN
        RAISE NOTICE 'Version % has wrong status: %', p_document_version_id, v_version_status;
        RETURN FALSE;
    END IF;
    
    -- 3. Delete old chunks for this version (idempotent)
    DELETE FROM document_chunks
    WHERE document_version_id = p_document_version_id;
    
    -- 4. Insert new chunks
    FOR v_chunk IN SELECT * FROM jsonb_array_elements(p_chunks)
    LOOP
        INSERT INTO document_chunks (
            document_version_id,
            project_id,
            chunk_index,
            content,
            heading_path,
            page_number,
            metadata,
            embedding
        ) VALUES (
            p_document_version_id,
            (v_chunk->>'project_id')::UUID,
            (v_chunk->>'chunk_index')::INTEGER,
            v_chunk->>'content',
            v_chunk->>'heading_path',
            (v_chunk->>'page_number')::INTEGER,
            (v_chunk->'metadata')::JSONB,
            (v_chunk->'embedding')::VECTOR(768)
        );
    END LOOP;
    
    -- 5. Update document version status to 'indexed'
    UPDATE document_versions
    SET status = 'indexed'
    WHERE id = p_document_version_id;
    
    -- 6. Update document status to 'indexed'
    UPDATE documents
    SET status = 'indexed'
    WHERE id = p_document_id;
    
    -- 7. Mark job as completed
    UPDATE ingestion_jobs
    SET 
        status = 'completed',
        completed_at = NOW()
    WHERE id = p_job_id;
    
    RETURN TRUE;
END;
$$;

GRANT EXECUTE ON FUNCTION replace_chunks_and_mark_indexed(UUID, UUID, UUID, JSONB) TO service_role;

COMMENT ON FUNCTION replace_chunks_and_mark_indexed IS
'Atomically replaces document chunks and marks version/document as indexed. Returns false if job or version state changed.';


-- ============================================================================
-- 5. Function: Mark embedding job as failed
-- ============================================================================

CREATE OR REPLACE FUNCTION mark_embedding_job_failed(
    p_job_id UUID,
    p_document_version_id UUID,
    p_error_message TEXT
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_job_status VARCHAR(50);
    v_document_id UUID;
BEGIN
    -- 1. Verify job is still running
    SELECT status INTO v_job_status
    FROM ingestion_jobs
    WHERE id = p_job_id
    FOR UPDATE;
    
    IF v_job_status IS NULL THEN
        RAISE NOTICE 'Job % not found', p_job_id;
        RETURN FALSE;
    END IF;
    
    IF v_job_status != 'running' THEN
        RAISE NOTICE 'Job % is not running (status: %)', p_job_id, v_job_status;
        RETURN FALSE;
    END IF;
    
    -- 2. Get document_id
    SELECT document_id INTO v_document_id
    FROM document_versions
    WHERE id = p_document_version_id;
    
    IF v_document_id IS NULL THEN
        RAISE NOTICE 'Version % not found', p_document_version_id;
        RETURN FALSE;
    END IF;
    
    -- 3. Update job status to 'failed'
    UPDATE ingestion_jobs
    SET 
        status = 'failed',
        error_message = p_error_message,
        completed_at = NOW()
    WHERE id = p_job_id;
    
    -- 4. Update version status to 'failed'
    UPDATE document_versions
    SET status = 'failed'
    WHERE id = p_document_version_id;
    
    -- 5. Update document status to 'failed'
    UPDATE documents
    SET status = 'failed'
    WHERE id = v_document_id;
    
    RETURN TRUE;
END;
$$;

GRANT EXECUTE ON FUNCTION mark_embedding_job_failed(UUID, UUID, TEXT) TO service_role;

COMMENT ON FUNCTION mark_embedding_job_failed IS
'Marks embedding job, version, and document as failed. Returns false if job state changed.';


-- ============================================================================
-- 6. Replace retry function to queue embed jobs for approved documents
-- ============================================================================

-- Drop old function if it exists
DROP FUNCTION IF EXISTS retry_document_ingestion(UUID);

-- Create new function that queues appropriate job type
CREATE OR REPLACE FUNCTION retry_document_ingestion(
    p_document_id UUID
)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions
AS $$
DECLARE
    v_current_version_id UUID;
    v_version_status VARCHAR(50);
    v_job_type VARCHAR(50);
    v_was_approved BOOLEAN;
BEGIN
    -- Get current version and its status
    SELECT 
        d.current_version_id,
        dv.status
    INTO 
        v_current_version_id,
        v_version_status
    FROM documents d
    INNER JOIN document_versions dv ON dv.id = d.current_version_id
    WHERE d.id = p_document_id;
    
    IF v_current_version_id IS NULL THEN
        RAISE NOTICE 'Document % not found or has no current version', p_document_id;
        RETURN FALSE;
    END IF;
    
    -- Check if this version was ever approved
    SELECT EXISTS(
        SELECT 1 FROM document_approvals
        WHERE document_version_id = v_current_version_id
        AND decision = 'approved'
    ) INTO v_was_approved;
    
    -- Determine job type based on approval history
    IF v_was_approved THEN
        -- Document was approved but indexing failed - queue embed job
        v_job_type := 'embed';
    ELSE
        -- Document needs full parse and validate
        v_job_type := 'parse_and_validate';
    END IF;
    
    -- Queue job (respects unique index)
    INSERT INTO ingestion_jobs (
        document_version_id,
        job_type,
        status,
        attempts,
        created_at
    )
    VALUES (
        v_current_version_id,
        v_job_type,
        'pending',
        0,
        NOW()
    )
    ON CONFLICT DO NOTHING;
    
    -- Reset statuses if needed
    IF v_version_status = 'failed' THEN
        UPDATE document_versions
        SET status = CASE 
            WHEN v_job_type = 'embed' THEN 'approved_pending_index'
            ELSE 'uploaded'
        END
        WHERE id = v_current_version_id;
        
        UPDATE documents
        SET status = CASE 
            WHEN v_job_type = 'embed' THEN 'approved_pending_index'
            ELSE 'uploaded'
        END
        WHERE id = p_document_id;
    END IF;
    
    RETURN TRUE;
END;
$$;

GRANT EXECUTE ON FUNCTION retry_document_ingestion(UUID) TO service_role;

COMMENT ON FUNCTION retry_document_ingestion IS
'Queues appropriate job type for retry: embed for approved docs, parse_and_validate for others';


-- ============================================================================
-- 7. Create HNSW index on embeddings (commented - enable when data exists)
-- ============================================================================

-- Uncomment after embeddings are generated:
-- CREATE INDEX idx_document_chunks_embedding_hnsw
-- ON document_chunks
-- USING hnsw (embedding vector_cosine_ops)
-- WITH (m = 16, ef_construction = 64);

COMMENT ON INDEX idx_document_chunks_embedding_hnsw IS
'HNSW index for fast similarity search on embeddings (cosine distance)';
