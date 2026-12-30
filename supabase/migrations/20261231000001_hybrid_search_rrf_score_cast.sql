BEGIN;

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
    v_match_count := GREATEST(1, LEAST(p_match_count, 20));
    v_candidate_count := GREATEST(1, LEAST(p_candidate_count, 100));

    v_keyword_query := replace(
        plainto_tsquery('english', p_query_text)::TEXT,
        '&',
        '|'
    )::TSQUERY;

    RETURN QUERY
    WITH base_filter AS (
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
            dv.id = d.current_version_id
            AND d.status = 'indexed'
            AND dv.status = 'indexed'
            AND p.status = 'active'
            AND dc.embedding IS NOT NULL
            AND (p_project_ids IS NULL OR dc.project_id = ANY(p_project_ids))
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
        rrf.rrf_score::double precision
    FROM rrf_scores rrf
    INNER JOIN base_filter bf ON rrf.chunk_id = bf.id
    ORDER BY rrf.rrf_score DESC, rrf.chunk_id
    LIMIT v_match_count;
END;
$$;

REVOKE ALL ON FUNCTION hybrid_search_chunks FROM PUBLIC;
REVOKE ALL ON FUNCTION hybrid_search_chunks FROM anon;
REVOKE ALL ON FUNCTION hybrid_search_chunks FROM authenticated;
GRANT EXECUTE ON FUNCTION hybrid_search_chunks TO service_role;

COMMIT;
