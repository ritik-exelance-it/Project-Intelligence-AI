BEGIN;

-- Phase 4: embed jobs for approved document versions.
-- Claiming, retries (3 attempts) and stale recovery reuse the Phase 3 functions
-- claim_ingestion_job, fail_ingestion_job and recover_stuck_ingestion_jobs.

CREATE UNIQUE INDEX idx_ingestion_jobs_embed_active_version
    ON public.ingestion_jobs (document_version_id)
    WHERE job_type = 'embed' AND status IN ('pending', 'running');

-- 1. Approval of the current version queues one embed job.
CREATE FUNCTION public.queue_embed_job_on_approval()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    INSERT INTO public.ingestion_jobs (document_version_id, job_type, status)
    SELECT NEW.document_version_id, 'embed', 'pending'
    FROM public.documents AS d
    WHERE d.current_version_id = NEW.document_version_id
    ON CONFLICT DO NOTHING;
    RETURN NEW;
END;
$$;

CREATE TRIGGER trigger_queue_embed_on_approval
    AFTER INSERT ON public.document_approvals
    FOR EACH ROW
    WHEN (NEW.decision = 'approved')
    EXECUTE FUNCTION public.queue_embed_job_on_approval();

-- 2. Queue documents approved before this migration.
INSERT INTO public.ingestion_jobs (document_version_id, job_type, status)
SELECT d.current_version_id, 'embed', 'pending'
FROM public.documents AS d
JOIN public.document_versions AS v ON v.id = d.current_version_id
WHERE d.status = 'approved_pending_index' AND v.status = 'approved_pending_index'
ON CONFLICT DO NOTHING;

-- 3. Store chunks and mark indexed in one transaction. Version, document and project
--    come from the job row, never from the caller. NULL means the lease was lost.
CREATE FUNCTION public.complete_embed_job(p_job_id UUID, p_attempt INTEGER, p_chunks JSONB)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, extensions, pg_temp
AS $$
DECLARE
    v_version_id UUID;
    v_doc public.documents;
    v_version public.document_versions;
BEGIN
    SELECT j.document_version_id INTO v_version_id
    FROM public.ingestion_jobs AS j
    WHERE j.id = p_job_id AND j.job_type = 'embed'
      AND j.status = 'running' AND j.attempts = p_attempt
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    SELECT d.* INTO v_doc
    FROM public.documents AS d
    JOIN public.document_versions AS v ON v.document_id = d.id
    WHERE v.id = v_version_id
    FOR UPDATE OF d;

    SELECT * INTO v_version FROM public.document_versions
    WHERE id = v_version_id FOR UPDATE;

    IF v_doc.current_version_id IS DISTINCT FROM v_version_id
       OR v_version.status <> 'approved_pending_index' THEN
        UPDATE public.ingestion_jobs
        SET status = 'cancelled', completed_at = now(),
            error_message = 'Version is no longer current and approved'
        WHERE id = p_job_id;
        RETURN 'superseded';
    END IF;

    IF COALESCE(jsonb_array_length(p_chunks), 0) = 0 THEN
        RAISE EXCEPTION 'No chunks to index' USING ERRCODE = '22023';
    END IF;

    DELETE FROM public.document_chunks WHERE document_version_id = v_version_id;

    INSERT INTO public.document_chunks
        (document_version_id, project_id, chunk_index, content,
         heading_path, page_number, metadata, embedding)
    SELECT v_version_id, v_version.project_id, c.chunk_index, c.content,
           c.heading_path, c.page_number, COALESCE(c.metadata, '{}'::jsonb),
           (c.embedding::text)::vector(768)
    FROM jsonb_to_recordset(p_chunks) AS c(
        chunk_index INTEGER, content TEXT, heading_path TEXT,
        page_number INTEGER, metadata JSONB, embedding JSONB);

    UPDATE public.document_versions SET status = 'indexed' WHERE id = v_version_id;
    UPDATE public.documents SET status = 'indexed' WHERE id = v_doc.id;
    UPDATE public.ingestion_jobs
    SET status = 'completed', completed_at = now(), error_message = NULL
    WHERE id = p_job_id;

    RETURN 'indexed';
END;
$$;

-- 4. Retry re-embeds an approved version; anything else is parsed again.
--    Same JSONB contract as Phase 3, so existing grants are kept.
CREATE OR REPLACE FUNCTION public.retry_document_ingestion(p_document_id UUID)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_doc public.documents;
    v_job_id UUID;
    v_job_type TEXT := 'parse_and_validate';
    v_status TEXT := 'uploaded';
BEGIN
    SELECT * INTO v_doc FROM public.documents WHERE id = p_document_id FOR UPDATE;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('outcome', 'not_found', 'message', 'Document not found');
    END IF;

    IF v_doc.current_version_id IS NULL
       OR v_doc.status NOT IN ('failed', 'uploaded')
       OR EXISTS (
            SELECT 1 FROM public.ingestion_jobs
            WHERE document_version_id = v_doc.current_version_id
              AND status IN ('pending', 'running')) THEN
        RETURN pg_catalog.jsonb_build_object(
            'outcome', 'conflict', 'message', 'Document has no failed processing to retry');
    END IF;

    IF EXISTS (
        SELECT 1 FROM public.document_approvals
        WHERE document_version_id = v_doc.current_version_id AND decision = 'approved') THEN
        v_job_type := 'embed';
        v_status := 'approved_pending_index';
    END IF;

    UPDATE public.document_versions SET status = v_status WHERE id = v_doc.current_version_id;
    UPDATE public.documents SET status = v_status WHERE id = p_document_id;
    INSERT INTO public.ingestion_jobs (document_version_id, job_type, status)
    VALUES (v_doc.current_version_id, v_job_type, 'pending')
    RETURNING id INTO v_job_id;

    RETURN pg_catalog.jsonb_build_object(
        'outcome', 'ok', 'job_id', v_job_id,
        'document_version_id', v_doc.current_version_id, 'status', v_status);
END;
$$;

-- Server-only: browsers must never be able to call these.
REVOKE ALL ON FUNCTION public.queue_embed_job_on_approval() FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.complete_embed_job(UUID, INTEGER, JSONB) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.complete_embed_job(UUID, INTEGER, JSONB) TO service_role;

COMMIT;
