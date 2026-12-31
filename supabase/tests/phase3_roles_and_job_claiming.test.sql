-- Integration assertions for migration 20261228180000_phase3_roles_and_job_claiming.sql.
-- Run against a local Supabase Postgres instance after applying migrations.

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgtap WITH SCHEMA extensions;
SELECT extensions.plan(1);

DO $$
DECLARE
    v_user_id UUID := gen_random_uuid();
    v_project_id UUID;
    v_doc_id UUID;
    v_ver_id UUID;
    v_job_id UUID;
    v_stale_job_id UUID;
    v_claimed_id UUID;
    v_claimed_again UUID;
    v_recovered_count INTEGER;
BEGIN
    -- 1. profiles.role defaults to 'user' and rejects arbitrary values.
    INSERT INTO auth.users (id, email) VALUES (v_user_id, 'phase3@example.test');
    IF (SELECT role FROM public.profiles WHERE id = v_user_id) <> 'user' THEN
        RAISE EXCEPTION 'Expected default role=user for new profile';
    END IF;

    BEGIN
        UPDATE public.profiles SET role = 'superadmin' WHERE id = v_user_id;
        RAISE EXCEPTION 'Expected profiles_role_check to reject invalid role';
    EXCEPTION WHEN check_violation THEN
        NULL;
    END;

    -- 2. claim_ingestion_job claims one pending job and leaves none for a second claim.
    INSERT INTO public.projects (name, slug, created_by)
    VALUES ('Phase 3 Test', 'phase3-test-' || v_user_id::text, v_user_id)
    RETURNING id INTO v_project_id;

    INSERT INTO public.documents (project_id, title, status, uploaded_by)
    VALUES (v_project_id, 'Test Doc', 'uploaded', v_user_id)
    RETURNING id INTO v_doc_id;

    INSERT INTO public.document_versions (document_id, original_filename, storage_path, status)
    VALUES (v_doc_id, 'test.txt', v_doc_id::text || '/test.txt', 'uploaded')
    RETURNING id INTO v_ver_id;

    INSERT INTO public.ingestion_jobs (document_version_id, job_type, status, attempts)
    VALUES (v_ver_id, 'parse_and_validate', 'pending', 0)
    RETURNING id INTO v_job_id;

    SELECT id INTO v_claimed_id FROM public.claim_ingestion_job(3, NULL);
    SELECT id INTO v_claimed_again FROM public.claim_ingestion_job(3, NULL);

    IF v_claimed_id <> v_job_id OR v_claimed_again IS NOT NULL THEN
        RAISE EXCEPTION 'Expected exactly one claim on single pending job';
    END IF;

    -- 3. recover_stuck_ingestion_jobs requeues stale running jobs under max_attempts.
    INSERT INTO public.ingestion_jobs (document_version_id, job_type, status, attempts, started_at)
    VALUES (v_ver_id, 'parse_and_validate', 'running', 1, NOW() - INTERVAL '10 minutes')
    RETURNING id INTO v_stale_job_id;

    SELECT COUNT(*) INTO v_recovered_count FROM public.recover_stuck_ingestion_jobs(300, 3);
    IF v_recovered_count < 1 THEN
        RAISE EXCEPTION 'Expected stale running job to be recovered';
    END IF;
    IF (SELECT status FROM public.ingestion_jobs WHERE id = v_stale_job_id) <> 'pending' THEN
        RAISE EXCEPTION 'Expected recovered job status=pending';
    END IF;
END;
$$;

SELECT extensions.pass('all assertions passed');
SELECT * FROM extensions.finish();

ROLLBACK;
