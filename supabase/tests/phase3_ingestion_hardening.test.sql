-- Integration assertions for migration 20261228200000_phase3_ingestion_hardening.sql.
-- Run against a local Supabase Postgres instance after applying migrations.

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgtap WITH SCHEMA extensions;
SELECT extensions.plan(1);

DO $$
DECLARE
    v_user UUID := gen_random_uuid();
    v_project UUID;
    v_doc UUID;
    v_ver UUID;
    v_job UUID;
    v_result JSONB;
BEGIN
    INSERT INTO auth.users (id, email) VALUES (v_user, 'hardening@example.test');
    INSERT INTO public.projects (name, slug, created_by)
    VALUES ('Hardening', 'hardening-' || v_user::text, v_user) RETURNING id INTO v_project;
    INSERT INTO public.documents (project_id, title, status, uploaded_by)
    VALUES (v_project, 'Doc', 'uploaded', v_user) RETURNING id INTO v_doc;
    INSERT INTO public.document_versions (document_id, original_filename, storage_path, status)
    VALUES (v_doc, 'a.txt', v_doc::text || '/a.txt', 'uploaded') RETURNING id INTO v_ver;
    UPDATE public.documents SET current_version_id = v_ver WHERE id = v_doc;

    -- A crashed final attempt fails the document, not just the job.
    INSERT INTO public.ingestion_jobs (document_version_id, job_type, status, attempts, started_at)
    VALUES (v_ver, 'parse_and_validate', 'running', 3, NOW() - INTERVAL '1 hour');
    UPDATE public.documents SET status = 'validating' WHERE id = v_doc;
    PERFORM public.recover_stuck_ingestion_jobs(300, 3);
    IF (SELECT status FROM public.documents WHERE id = v_doc) <> 'failed' THEN
        RAISE EXCEPTION 'Expected document to fail with its stale job';
    END IF;

    -- Retry queues exactly one job.
    IF public.retry_document_ingestion(v_doc) ->> 'outcome' <> 'ok' THEN
        RAISE EXCEPTION 'Expected retry to be accepted';
    END IF;
    IF public.retry_document_ingestion(v_doc) ->> 'outcome' <> 'conflict' THEN
        RAISE EXCEPTION 'Expected second retry to conflict';
    END IF;

    SELECT id INTO v_job FROM public.claim_ingestion_job(3, NULL);

    -- A stale attempt number cannot write results.
    IF public.complete_ingestion_job(v_job, 99, 'x', '{}', 'passed', 'low', 's', '[]') IS NOT NULL THEN
        RAISE EXCEPTION 'Expected lost lease to be ignored';
    END IF;

    IF public.complete_ingestion_job(
        v_job, 1, 'hello', '{}', 'review_required', 'high', 's',
        '[{"check_name":"prompt_injection","status":"review_required","severity":"high","details":"d"}]'
    ) <> 'review_required' THEN
        RAISE EXCEPTION 'Expected review_required';
    END IF;
    IF (SELECT COUNT(*) FROM public.validation_checks c
        JOIN public.validation_reports r ON r.id = c.report_id
        WHERE r.document_version_id = v_ver) <> 1 THEN
        RAISE EXCEPTION 'Expected one stored check';
    END IF;

    v_result := public.review_document_version(v_doc, NULL, v_user, 'approved', '  ');
    IF v_result ->> 'outcome' <> 'notes_required' THEN
        RAISE EXCEPTION 'Expected notes to be required, got %', v_result;
    END IF;
    v_result := public.review_document_version(v_doc, gen_random_uuid(), v_user, 'approved', 'ok');
    IF v_result ->> 'outcome' <> 'conflict' THEN
        RAISE EXCEPTION 'Expected non-current version to conflict';
    END IF;
    v_result := public.review_document_version(v_doc, v_ver, v_user, 'approved', 'checked');
    IF v_result ->> 'status' <> 'approved_pending_index' THEN
        RAISE EXCEPTION 'Expected approval, got %', v_result;
    END IF;
    IF public.review_document_version(v_doc, v_ver, v_user, 'rejected', NULL) ->> 'outcome' <> 'conflict' THEN
        RAISE EXCEPTION 'Expected second decision to conflict';
    END IF;

    -- Browsers cannot call the state-transition functions.
    IF has_function_privilege('authenticated',
        'public.review_document_version(uuid,uuid,uuid,text,text)', 'EXECUTE') THEN
        RAISE EXCEPTION 'authenticated must not execute review function';
    END IF;
END;
$$;

SELECT extensions.pass('all assertions passed');
SELECT * FROM extensions.finish();

ROLLBACK;
