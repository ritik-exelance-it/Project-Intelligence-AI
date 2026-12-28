BEGIN;

-- 1. Add backend-enforced role column to profiles (defaults to least-privilege 'user').
ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS role VARCHAR(50) NOT NULL DEFAULT 'user';

ALTER TABLE public.profiles
    DROP CONSTRAINT IF EXISTS profiles_role_check,
    ADD CONSTRAINT profiles_role_check
    CHECK (role IN ('user', 'admin'));

-- Keep new auth users at role='user' and never overwrite an existing role on conflict.
CREATE OR REPLACE FUNCTION public.handle_new_auth_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    INSERT INTO public.profiles (id, email, is_active, role)
    VALUES (
        NEW.id,
        COALESCE(NEW.email, ''),
        FALSE,
        'user'
    )
    ON CONFLICT (id) DO UPDATE
    SET email = COALESCE(EXCLUDED.email, public.profiles.email),
        is_active = public.profiles.is_active,
        role = public.profiles.role;

    RETURN NEW;
END;
$$;

REVOKE ALL ON FUNCTION public.handle_new_auth_user() FROM PUBLIC, anon, authenticated;

-- 2. Constrain document_approvals.decision to canonical review decisions.
ALTER TABLE public.document_approvals
    DROP CONSTRAINT IF EXISTS document_approvals_decision_check,
    ADD CONSTRAINT document_approvals_decision_check
    CHECK (decision IN ('approved', 'rejected'));

-- 3. Partial indexes to keep pending job claiming and stale-running recovery fast.
CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_pending_claim
    ON public.ingestion_jobs (created_at, id)
    WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_running_started
    ON public.ingestion_jobs (started_at)
    WHERE status = 'running';

-- 4. Atomically claim one pending ingestion job using FOR UPDATE SKIP LOCKED.
CREATE OR REPLACE FUNCTION public.claim_ingestion_job(
    p_max_attempts INTEGER DEFAULT 3,
    p_job_types TEXT[] DEFAULT NULL
)
RETURNS SETOF public.ingestion_jobs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_job_id UUID;
BEGIN
    SELECT j.id
    INTO v_job_id
    FROM public.ingestion_jobs AS j
    WHERE j.status = 'pending'
      AND j.attempts < p_max_attempts
      AND (p_job_types IS NULL OR j.job_type = ANY(p_job_types))
    ORDER BY j.created_at ASC, j.id ASC
    LIMIT 1
    FOR UPDATE SKIP LOCKED;

    IF v_job_id IS NULL THEN
        RETURN;
    END IF;

    RETURN QUERY
    UPDATE public.ingestion_jobs AS j
    SET status = 'running',
        attempts = j.attempts + 1,
        started_at = pg_catalog.now(),
        error_message = NULL
    WHERE j.id = v_job_id
    RETURNING j.*;
END;
$$;

REVOKE ALL ON FUNCTION public.claim_ingestion_job(INTEGER, TEXT[]) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.claim_ingestion_job(INTEGER, TEXT[]) TO service_role;

-- 5. Recover ingestion jobs stuck in 'running' past the configured lease duration.
CREATE OR REPLACE FUNCTION public.recover_stuck_ingestion_jobs(
    p_stale_after_seconds INTEGER DEFAULT 300,
    p_max_attempts INTEGER DEFAULT 3
)
RETURNS SETOF public.ingestion_jobs
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
BEGIN
    RETURN QUERY
    UPDATE public.ingestion_jobs AS j
    SET status = CASE
            WHEN j.attempts >= p_max_attempts THEN 'failed'
            ELSE 'pending'
        END,
        started_at = CASE
            WHEN j.attempts >= p_max_attempts THEN j.started_at
            ELSE NULL
        END,
        completed_at = CASE
            WHEN j.attempts >= p_max_attempts THEN pg_catalog.now()
            ELSE NULL
        END,
        error_message = CASE
            WHEN j.attempts >= p_max_attempts THEN 'Exceeded maximum attempts after running job timed out'
            ELSE 'Recovered from stale running state'
        END
    WHERE j.status = 'running'
      AND j.started_at IS NOT NULL
      AND j.started_at < pg_catalog.now() - pg_catalog.make_interval(secs => p_stale_after_seconds)
    RETURNING j.*;
END;
$$;

REVOKE ALL ON FUNCTION public.recover_stuck_ingestion_jobs(INTEGER, INTEGER) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.recover_stuck_ingestion_jobs(INTEGER, INTEGER) TO service_role;

COMMIT;
