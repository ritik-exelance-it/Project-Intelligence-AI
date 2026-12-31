-- Integration assertions for migration 20261230000000_embed_jobs.sql.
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
    v_job public.ingestion_jobs;
    v_chunks JSONB;
    v_fn TEXT;
BEGIN
    INSERT INTO auth.users (id, email) VALUES (v_user, 'embed@example.test');
    INSERT INTO public.projects (name, slug, created_by)
    VALUES ('Embed', 'embed-' || v_user::text, v_user) RETURNING id INTO v_project;
    INSERT INTO public.documents (project_id, title, status, uploaded_by)
    VALUES (v_project, 'Doc', 'pending_review', v_user) RETURNING id INTO v_doc;
    INSERT INTO public.document_versions (document_id, original_filename, storage_path, status)
    VALUES (v_doc, 'a.txt', v_doc::text || '/a.txt', 'pending_review') RETURNING id INTO v_ver;
    UPDATE public.documents SET current_version_id = v_ver WHERE id = v_doc;

    PERFORM public.review_document_version(v_doc, v_ver, v_user, 'approved', 'ok');
    IF (SELECT COUNT(*) FROM public.ingestion_jobs
        WHERE document_version_id = v_ver AND job_type = 'embed') <> 1 THEN
        RAISE EXCEPTION 'Expected approval to queue one embed job';
    END IF;

    -- Three failed attempts fail the document.
    FOR i IN 1..3 LOOP
        SELECT * INTO v_job FROM public.claim_ingestion_job(3, ARRAY['embed']);
        PERFORM public.fail_ingestion_job(v_job.id, v_job.attempts, 'down', 3, FALSE);
    END LOOP;
    IF (SELECT status FROM public.documents WHERE id = v_doc) <> 'failed' THEN
        RAISE EXCEPTION 'Expected failure after three attempts';
    END IF;

    IF public.retry_document_ingestion(v_doc) ->> 'status' <> 'approved_pending_index' THEN
        RAISE EXCEPTION 'Expected retry to re-embed the approved version';
    END IF;
    SELECT * INTO v_job FROM public.claim_ingestion_job(3, ARRAY['embed']);

    v_chunks := jsonb_build_array(jsonb_build_object(
        'chunk_index', 0, 'content', 'hello', 'heading_path', '', 'metadata', '{}'::jsonb,
        'embedding', (SELECT jsonb_agg(0.1) FROM generate_series(1, 768))));

    IF public.complete_embed_job(v_job.id, 99, v_chunks) IS NOT NULL THEN
        RAISE EXCEPTION 'Expected a stale attempt to be ignored';
    END IF;
    IF public.complete_embed_job(v_job.id, v_job.attempts, v_chunks) <> 'indexed' THEN
        RAISE EXCEPTION 'Expected indexed';
    END IF;
    IF (SELECT COUNT(*) FROM public.document_chunks
        WHERE document_version_id = v_ver AND project_id = v_project) <> 1
       OR (SELECT status FROM public.documents WHERE id = v_doc) <> 'indexed' THEN
        RAISE EXCEPTION 'Expected one chunk and an indexed document';
    END IF;

    -- A version that stopped being approved is never indexed.
    INSERT INTO public.ingestion_jobs (document_version_id, job_type, status, attempts)
    VALUES (v_ver, 'embed', 'running', 1) RETURNING * INTO v_job;
    IF public.complete_embed_job(v_job.id, 1, v_chunks) <> 'superseded' THEN
        RAISE EXCEPTION 'Expected superseded';
    END IF;

    FOREACH v_fn IN ARRAY ARRAY[
        'public.complete_embed_job(uuid,integer,jsonb)',
        'public.retry_document_ingestion(uuid)'] LOOP
        IF has_function_privilege('anon', v_fn, 'EXECUTE')
           OR has_function_privilege('authenticated', v_fn, 'EXECUTE') THEN
            RAISE EXCEPTION 'Browsers must not execute %', v_fn;
        END IF;
    END LOOP;
END;
$$;

SELECT extensions.pass('all assertions passed');
SELECT * FROM extensions.finish();

ROLLBACK;
