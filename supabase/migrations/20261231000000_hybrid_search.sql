-- ============================================================================
-- Phase 4: Hybrid Search (Vector + Keyword + RRF)
-- ============================================================================
-- This migration creates a hybrid search function that combines:
-- 1. Vector similarity search using HNSW index on embeddings
-- 2. Full-text keyword search using GIN index on content_tsv
-- 3. Reciprocal Rank Fusion (RRF) to merge both result sets
--
-- Only returns chunks from:
-- - Current document versions (d.current_version_id = dv.id)
-- - Indexed documents and versions (status = 'indexed')
-- - Active projects (status = 'active')
-- - Non-null embeddings
-- ============================================================================

BEGIN;

-- ============================================================================
-- Check pgvector version and enable iterative scan if 0.8+
-- ============================================================================
-- pgvector 0.8.0+ supports hnsw.iterative_scan for better filtered recall.
-- Earlier versions ignore this setting.
DO $$
DECLARE
    v_pgvector_version TEXT;
    v_major INT;
    v_minor INT;
BEGIN
    -- Get pgvector version
    SELECT extversion INTO v_pgvector_version
    FROM pg_extension
    WHERE extname = 'vector';
    
    -- Parse major.minor
    IF v_pgvector_version IS NOT NULL THEN
        v_major := split_part(v_pgvector_version, '.', 1)::INT;
        v_minor := split_part(v_pgvector_version, '.', 2)::INT;
        
        -- Enable strict_order for 0.8+
        IF (v_major > 0) OR (v_major = 0 AND v_minor >= 8) THEN
            RAISE NOTICE 'pgvector % detected, enabling hnsw.iterative_scan', v_pgvector_version;
            EXECUTE 'ALTER DATABASE ' || current_database() || ' SET hnsw.iterative_scan = strict_order';
        ELSE
            RAISE NOTICE 'pgvector % does not support iterative_scan', v_pgvector_version;
        END IF;
    END IF;
END $$;

-- ============================================================================
-- Hybrid search function
-- ============================================================================

CREATE OR REPLACE FUNCTION hybrid_search_chunks(
    p_query_text TEXT,
    p_query_embedding VECTOR(768),
    p_project_ids UUID[] DEFAULT NULL,
    p_document_ids UUID[] DEFAULT NULL,
    p_match_count INT DEFAULT 10,
    p_candidate_count INT DEFAULT 40
)
RETURNS TABLE(
    chunk_id UUID,
    document_id UUID,
    version_id UUID,
    project_id UUID,
    project_name VARCHAR(255),
    document_title VARCHAR(500),
    filename VARCHAR(500),
    heading_path TEXT,
    page_number INT,
    chunk_index INT,
    content TEXT,
    metadata JSONB,
    vector_rank INT,
    keyword_rank INT,
    rrf_score FLOAT
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
    v_match_count INT;
    v_candidate_count INT;
    v_keyword_query TSQUERY;
BEGIN
    -- Clamp counts to safe ranges
    v_match_count := GREATEST(1, LEAST(p_match_count, 20));
    v_candidate_count := GREATEST(1, LEAST(p_candidate_count, 100));
    
    -- Build keyword query: convert AND to OR for better recall
    -- plainto_tsquery handles punctuation safely
    v_keyword_query := replace(
        plainto_tsquery('english', p_query_text)::TEXT,
        '&',
        '|'
    )::TSQUERY;
    
    -- Return hybrid results using RRF
    RETURN QUERY
    WITH base_filter AS (
        -- Common filtering logic applied to both vector and keyword searches
        SELECT 
            dc.id,
            dc.document_version_id,
            dc.project_id,
            dc.heading_path,
            dc.page_number,
            dc.chunk_index,
            dc.content,
            dc.metadata,
            dc.embedding,
            dc.content_tsv,
            d.id AS doc_id,
            d.title AS doc_title,
            dv.original_filename,
            p.name AS proj_name
        FROM document_chunks dc
        INNER JOIN document_versions dv ON dc.document_version_id = dv.id
        INNER JOIN documents d ON dv.document_id = d.id
        INNER JOIN projects p ON dc.project_id = p.id
        WHERE
            -- Only current versions
            dv.id = d.current_version_id
            -- Only indexed documents
            AND d.status = 'indexed'
            AND dv.status = 'indexed'
            -- Only active projects
            AND p.status = 'active'
            -- Only chunks with embeddings
            AND dc.embedding IS NOT NULL
            -- Optional project filter
            AND (p_project_ids IS NULL OR dc.project_id = ANY(p_project_ids))
            -- Optional document filter
            AND (p_document_ids IS NULL OR d.id = ANY(p_document_ids))
    ),
    vector_search AS (
        SELECT
            id,
            ROW_NUMBER() OVER (ORDER BY embedding <=> p_query_embedding)::INT AS rank
        FROM base_filter
        ORDER BY embedding <=> p_query_embedding
        LIMIT v_candidate_count
    ),
    keyword_search AS (
        SELECT
            id,
            ROW_NUMBER() OVER (ORDER BY ts_rank_cd(content_tsv, v_keyword_query) DESC)::INT AS rank
        FROM base_filter
        WHERE content_tsv @@ v_keyword_query
        ORDER BY ts_rank_cd(content_tsv, v_keyword_query) DESC
        LIMIT v_candidate_count
    ),
    rrf_scores AS (
        SELECT
            COALESCE(vs.id, ks.id) AS chunk_id,
            vs.rank AS vector_rank,
            ks.rank AS keyword_rank,
            -- RRF formula: missing ranks contribute 0
            COALESCE(1.0 / (60 + vs.rank), 0) + 
            COALESCE(1.0 / (60 + ks.rank), 0) AS rrf_score
        FROM vector_search vs
        FULL OUTER JOIN keyword_search ks ON vs.id = ks.id
    )
    SELECT
        rrf.chunk_id,
        bf.doc_id AS document_id,
        bf.document_version_id AS version_id,
        bf.project_id,
        bf.proj_name AS project_name,
        bf.doc_title AS document_title,
        bf.original_filename AS filename,
        bf.heading_path,
        bf.page_number,
        bf.chunk_index,
        bf.content,
        bf.metadata,
        rrf.vector_rank,
        rrf.keyword_rank,
        rrf.rrf_score
    FROM rrf_scores rrf
    INNER JOIN base_filter bf ON rrf.chunk_id = bf.id
    ORDER BY rrf.rrf_score DESC, rrf.chunk_id  -- Deterministic tie-break
    LIMIT v_match_count;
END;
$$;

-- Revoke default permissions and grant only to service_role
REVOKE ALL ON FUNCTION hybrid_search_chunks FROM PUBLIC;
REVOKE ALL ON FUNCTION hybrid_search_chunks FROM anon;
REVOKE ALL ON FUNCTION hybrid_search_chunks FROM authenticated;
GRANT EXECUTE ON FUNCTION hybrid_search_chunks TO service_role;

COMMENT ON FUNCTION hybrid_search_chunks IS
'Hybrid search combining vector similarity and keyword matching with RRF. Returns only current indexed chunks from active projects.';

COMMIT;
