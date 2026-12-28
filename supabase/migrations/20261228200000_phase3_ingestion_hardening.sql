BEGIN;

-- Phase 3 hardening: every multi-table state transition runs in one transaction.

-- 1. Finish a claimed job. The (status, attempts) pair is the lease: a worker that
--    was timed out and replaced cannot overwrite the newer attempt's results.
CREATE OR REPLACE FUNCTION public.complete_ingestion_job(
    p_job_id UUID,
    p_attempt INTEGER,
    p_extracted_text TEXT,
    p_extraction_metadata JSONB,
    p_overall_status TEXT,
    p_risk_level TEXT,
    p_summary TEXT,
    p_checks JSONB
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_version_id UUID;
    v_report_id UUID;
    v_status TEXT;
BEGIN
    SELECT j.document_version_id INTO v_version_id
    FROM public.ingestion_jobs AS j
    WHERE j.id = p_job_id AND j.status = 'running' AND j.attempts = p_attempt
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    v_status := CASE WHEN p_overall_status = 'review_required'
                     THEN 'review_required' ELSE 'pending_review' END;

    INSERT INTO public.validation_reports
        (document_version_id, overall_status, risk_level, summary)
    VALUES (v_version_id, p_overall_status, p_risk_level, p_summary)
    RETURNING id INTO v_report_id;

    INSERT INTO public.validation_checks (report_id, check_name, status, severity, details)
    SELECT v_report_id, c.check_name, c.status, c.severity, c.details
    FROM pg_catalog.jsonb_to_recordset(p_checks)
        AS c(check_name TEXT, status TEXT, severity TEXT, details TEXT);

    UPDATE public.document_versions
    SET extracted_text = p_extracted_text,
        extraction_metadata = p_extraction_metadata,
        status = v_status
    WHERE id = v_version_id;

    UPDATE public.documents SET status = v_status
    WHERE current_version_id = v_version_id;

    UPDATE public.ingestion_jobs
    SET status = 'completed', completed_at = pg_catalog.now(), error_message = NULL
    WHERE id = p_job_id;

    RETURN v_status;
END;
$$;

-- 2. Record a failed attempt: requeue, or fail the job, version and document together.
CREATE OR REPLACE FUNCTION public.fail_ingestion_job(
    p_job_id UUID,
    p_attempt INTEGER,
    p_error TEXT,
    p_max_attempts INTEGER DEFAULT 3,
    p_permanent BOOLEAN DEFAULT FALSE
)
RETURNS TEXT
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_version_id UUID;
BEGIN
    SELECT j.document_version_id INTO v_version_id
    FROM public.ingestion_jobs AS j
    WHERE j.id = p_job_id AND j.status = 'running' AND j.attempts = p_attempt
    FOR UPDATE;

    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    IF NOT p_permanent AND p_attempt < p_max_attempts THEN
        UPDATE public.ingestion_jobs
        SET status = 'pending', started_at = NULL, error_message = p_error
        WHERE id = p_job_id;
        RETURN 'pending';
    END IF;

    UPDATE public.ingestion_jobs
    SET status = 'failed', completed_at = pg_catalog.now(), error_message = p_error
    WHERE id = p_job_id;
    UPDATE public.document_versions SET status = 'failed' WHERE id = v_version_id;
    UPDATE public.documents SET status = 'failed' WHERE current_version_id = v_version_id;
    RETURN 'failed';
END;
$$;

-- 3. Stale recovery must also fail the document, or it stays 'validating' forever.
CREATE OR REPLACE FUNCTION public.recover_stuck_ingestion_jobs(
    p_stale_after_seconds INTEGER DEFAULT 300,
    p_max_attempts INTEGER DEFAULT 3
)
RETURNS SETOF public.ingestion_jobs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_job public.ingestion_jobs;
BEGIN
    FOR v_job IN
        UPDATE public.ingestion_jobs AS j
        SET status = CASE WHEN j.attempts >= p_max_attempts THEN 'failed' ELSE 'pending' END,
            started_at = CASE WHEN j.attempts >= p_max_attempts THEN j.started_at END,
            completed_at = CASE WHEN j.attempts >= p_max_attempts THEN pg_catalog.now() END,
            error_message = CASE
                WHEN j.attempts >= p_max_attempts
                    THEN 'Exceeded maximum attempts after running job timed out'
                ELSE 'Recovered from stale running state'
            END
        WHERE j.status = 'running'
          AND j.started_at < pg_catalog.now()
              - pg_catalog.make_interval(secs => p_stale_after_seconds)
        RETURNING j.*
    LOOP
        IF v_job.status = 'failed' THEN
            UPDATE public.document_versions SET status = 'failed'
            WHERE id = v_job.document_version_id;
            UPDATE public.documents SET status = 'failed'
            WHERE current_version_id = v_job.document_version_id;
        END IF;
        RETURN NEXT v_job;
    END LOOP;
END;
$$;

-- 4. Atomic human review of the current version, with its audit record.
CREATE OR REPLACE FUNCTION public.review_document_version(
    p_document_id UUID,
    p_version_id UUID,
    p_reviewer_id UUID,
    p_decision TEXT,
    p_notes TEXT
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_doc public.documents;
    v_version_status TEXT;
    v_target TEXT;
    v_approval_id UUID;
BEGIN
    IF p_decision NOT IN ('approved', 'rejected') THEN
        RAISE EXCEPTION 'Invalid review decision' USING ERRCODE = '22023';
    END IF;

    SELECT * INTO v_doc FROM public.documents WHERE id = p_document_id FOR UPDATE;
    IF NOT FOUND THEN
        RETURN pg_catalog.jsonb_build_object('outcome', 'not_found', 'message', 'Document not found');
    END IF;

    IF v_doc.current_version_id IS NULL
       OR (p_version_id IS NOT NULL AND p_version_id <> v_doc.current_version_id) THEN
        RETURN pg_catalog.jsonb_build_object(
            'outcome', 'conflict', 'message', 'Only the current document version can be reviewed');
    END IF;

    SELECT status INTO v_version_status FROM public.document_versions
    WHERE id = v_doc.current_version_id FOR UPDATE;

    IF v_doc.status NOT IN ('pending_review', 'review_required')
       OR v_version_status NOT IN ('pending_review', 'review_required') THEN
        RETURN pg_catalog.jsonb_build_object(
            'outcome', 'conflict',
            'message', pg_catalog.format(
                'Document is not awaiting review (document: %s, version: %s)',
                v_doc.status, v_version_status));
    END IF;

    -- Overriding a flagged document needs a written reason.
    IF p_decision = 'approved' AND v_version_status = 'review_required'
       AND pg_catalog.btrim(COALESCE(p_notes, '')) = '' THEN
        RETURN pg_catalog.jsonb_build_object(
            'outcome', 'notes_required',
            'message', 'Reviewer notes are required to approve a flagged document');
    END IF;

    v_target := CASE WHEN p_decision = 'approved'
                     THEN 'approved_pending_index' ELSE 'rejected' END;

    UPDATE public.document_versions SET status = v_target WHERE id = v_doc.current_version_id;
    UPDATE public.documents SET status = v_target WHERE id = p_document_id;
    INSERT INTO public.document_approvals
        (document_version_id, reviewer_id, decision, reviewer_notes)
    VALUES (v_doc.current_version_id, p_reviewer_id, p_decision, p_notes)
    RETURNING id INTO v_approval_id;

    RETURN pg_catalog.jsonb_build_object(
        'outcome', 'ok',
        'approval_id', v_approval_id,
        'document_version_id', v_doc.current_version_id,
        'status', v_target);
END;
$$;

-- 5. Retry failed processing (or enqueue an upload that never got a job).
CREATE OR REPLACE FUNCTION public.retry_document_ingestion(p_document_id UUID)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_doc public.documents;
    v_job_id UUID;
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

    UPDATE public.document_versions SET status = 'uploaded' WHERE id = v_doc.current_version_id;
    UPDATE public.documents SET status = 'uploaded' WHERE id = p_document_id;
    INSERT INTO public.ingestion_jobs (document_version_id, job_type, status)
    VALUES (v_doc.current_version_id, 'parse_and_validate', 'pending')
    RETURNING id INTO v_job_id;

    RETURN pg_catalog.jsonb_build_object(
        'outcome', 'ok', 'job_id', v_job_id,
        'document_version_id', v_doc.current_version_id);
END;
$$;

-- Server-only: browsers must never be able to call these.
REVOKE ALL ON FUNCTION public.complete_ingestion_job(UUID, INTEGER, TEXT, JSONB, TEXT, TEXT, TEXT, JSONB) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.fail_ingestion_job(UUID, INTEGER, TEXT, INTEGER, BOOLEAN) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.recover_stuck_ingestion_jobs(INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.review_document_version(UUID, UUID, UUID, TEXT, TEXT) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.retry_document_ingestion(UUID) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.complete_ingestion_job(UUID, INTEGER, TEXT, JSONB, TEXT, TEXT, TEXT, JSONB) TO service_role;
GRANT EXECUTE ON FUNCTION public.fail_ingestion_job(UUID, INTEGER, TEXT, INTEGER, BOOLEAN) TO service_role;
GRANT EXECUTE ON FUNCTION public.recover_stuck_ingestion_jobs(INTEGER, INTEGER) TO service_role;
GRANT EXECUTE ON FUNCTION public.review_document_version(UUID, UUID, UUID, TEXT, TEXT) TO service_role;
GRANT EXECUTE ON FUNCTION public.retry_document_ingestion(UUID) TO service_role;

COMMIT;
